"""Choose relevant tools and bound the conversation sent to the classroom model."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

TOOL_GROUPS = {
    "board": (
        "get_board_state", "get_selection", "get_pending_questions", "inspect_board_visual",
        "list_documents", "search_documents",
        "annotate_selection", "add_formula", "add_text", "add_sticky", "add_arrow", "add_shape",
        "update_element", "delete_element", "undo_agent_action", "highlight_region", "focus_region",
        "move_pointer", "list_pages", "create_page", "answer_question",
    ),
    "lecture": ("get_lecture_state", "create_lecture", "add_lecture_step", "add_lecture_explanation", "link_lecture_elements"),
    "simulation": ("get_simulation_catalog", "add_simulation", "set_simulation_params", "add_plot"),
    "compute": ("verify_math_python",),
    "study": ("create_exercise", "record_mastery", "ask_student"),
    "memory": ("memory_get", "memory_update"),
    "skills": ("list_skills", "read_skill"),
}

LOAD_TOOLS = {
    "type": "function",
    "function": {
        "name": "load_tools",
        "description": "Mở thêm nhóm công cụ khi nhiệm vụ cần thao tác hoặc kiểm chứng.",
        "parameters": {
            "type": "object",
            "properties": {"group": {"type": "string", "enum": list(TOOL_GROUPS)}},
            "required": ["group"],
        },
    },
}

INTENTS = {
    "board": r"\b(bang|board|khoanh|vung chon|chon doi tuong|anh|pdf|sgk|sach|tai lieu|giu nguyen net|viet len|ghi chu|so do|highlight|annotate)\b",
    "lecture": r"\b(bai giang|bai moi|giang bai|giang ve|lecture|buoi hoc|tiep tuc buoc)\b",
    "simulation": r"\b(mo phong|thi nghiem ao|do thi|truc quan|simulation|matter|mafs|plot|graph|visualize)\b",
    "compute": r"\b(tinh|giai|kiem chung|kiem tra|chung minh|dao ham|tich phan|xac suat|don vi|thuat toan|sympy|compute|verify|solve)\b",
    "study": r"\b(luyen tap|bai tap|cham bai|kiem tra kien thuc|quiz|exercise|practice)\b",
    "memory": r"\b(bo nho|ghi nho|nho giup|tien do|lo hong|memory|mastery)\b",
    "skills": r"\b(skill|ky nang)\b",
}

READ_TOOLS = frozenset({
    "get_board_state", "get_selection", "get_pending_questions", "inspect_board_visual",
    "list_documents", "search_documents",
    "get_lecture_state", "get_simulation_catalog", "list_pages", "list_skills", "read_skill", "memory_get",
})
STABLE_READ_TOOLS = frozenset({"get_simulation_catalog", "list_skills", "read_skill", "verify_math_python"})
MUTATION_TOOLS = frozenset(
    name for group in TOOL_GROUPS.values() for name in group if name not in READ_TOOLS | STABLE_READ_TOOLS
)


def initial_tool_groups(prompt: str, context: dict[str, Any]) -> set[str]:
    normalized = "".join(char for char in unicodedata.normalize("NFD", prompt.lower()) if not unicodedata.combining(char))
    normalized = normalized.replace("đ", "d")
    groups = {group for group, pattern in INTENTS.items() if re.search(pattern, normalized)}
    if context.get("selectionBox") or context.get("selectedIds"):
        groups.add("board")
    if "lecture" in groups:
        groups.add("board")
    return groups


def available_tools(schemas: list[dict[str, Any]], groups: set[str], adaptive: bool) -> list[dict[str, Any]]:
    if not adaptive:
        return schemas
    names = {name for group in groups for name in TOOL_GROUPS[group]}
    return [tool for tool in schemas if tool["function"]["name"] in names] + [LOAD_TOOLS]


def short_text(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head = limit * 3 // 4
    return text[:head] + "\n[…]\n" + text[-(limit - head - 5):]


def history_messages(turns: list[tuple[str, str]], budget: int = 5000) -> list[dict[str, str]]:
    pairs = []
    for question, answer in reversed(turns):
        # Keep a complete newest pair when possible. Older material gets the remaining budget.
        if pairs and budget < 500:
            break
        user = short_text(question, min(1100, budget // 2))
        assistant = short_text(answer, min(2000, budget - len(user)))
        pairs.append(({"role": "user", "content": user}, {"role": "assistant", "content": assistant}))
        budget -= len(user) + len(assistant)
    return [message for pair in reversed(pairs) for message in pair]
