"""Choose relevant tools and bound the conversation sent to the classroom model."""

from __future__ import annotations

import re
from typing import Any

from .pedagogy.intent import (
    TeachingIntent,
    infer_teaching_intent,
    is_simulation_edit,
    normalize_vietnamese,
)

TOOL_GROUPS = {
    "board": (
        "get_board_state", "get_selection", "get_pending_questions", "inspect_board_visual",
        "list_documents", "search_documents",
        "annotate_selection", "add_formula", "add_text", "add_sticky", "add_arrow", "add_shape", "add_flowchart", "add_mermaid_diagram",
        "update_element", "delete_element", "undo_agent_action", "highlight_region", "focus_region",
        "move_pointer", "reflow_board", "apply_board_layout", "list_pages", "create_page", "update_page", "request_page_deletion", "answer_question",
    ),
    "lecture": ("get_lecture_state", "create_lecture", "add_lecture_step", "add_lecture_explanation", "link_lecture_elements"),
    "simulation": ("get_simulation_catalog", "get_simulation_state", "add_simulation", "set_simulation_params", "add_plot", "add_python_figure"),
    "compute": ("verify_math_python",),
    "study": ("create_exercise", "record_mastery", "ask_student"),
    "memory": ("memory_get", "memory_update"),
    "skills": ("list_skills", "read_skill"),
    "research": ("search_web", "fetch_web"),
}

LOAD_TOOLS = {
    "type": "function",
    "function": {
        "name": "load_tools",
        "description": "Load a tool group when the current request needs its actions or checks.",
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
    "simulation": r"\b(mo phong|thi nghiem ao|do thi|bieu do|truc quan|simulation|matter|mafs|plotly|function-plot|plot|graph|visualize|matplotlib|heatmap|ban do nhiet|duong dong muc|mat 3d|3d|vector|tiem can|tiep tuyen|ham an|ham so|ma tran|bang so sanh|flashcard|trac nghiem)\b",
    "compute": r"\b(tinh|giai|kiem chung|kiem tra|chung minh|dao ham|tich phan|xac suat|don vi|thuat toan|sympy|compute|verify|solve)\b",
    "study": r"\b(luyen tap|bai tap|cham bai|kiem tra kien thuc|quiz|exercise|practice)\b",
    "memory": r"\b(bo nho|ghi nho|nho giup|tien do|lo hong|memory|mastery)\b",
    "skills": r"\b(skill|ky nang)\b",
    "research": r"https?://|\b(tra mang|tra cuu|tim nguon|tim tren mang|nguon chinh thuc|cap nhat moi nhat|web search|look up|official sources?|browse the web|latest)\b",
}

READ_TOOLS = frozenset({
    "get_board_state", "get_selection", "get_pending_questions", "inspect_board_visual", "get_simulation_state",
    "list_documents", "search_documents",
    "search_web", "fetch_web",
    "get_lecture_state", "get_simulation_catalog", "list_pages", "list_skills", "read_skill", "memory_get",
})
STABLE_READ_TOOLS = frozenset({"get_simulation_catalog", "list_skills", "read_skill", "verify_math_python"})
MUTATION_TOOLS = frozenset(
    name for group in TOOL_GROUPS.values() for name in group if name not in READ_TOOLS | STABLE_READ_TOOLS
)

INTENT_TOOL_GROUPS = {
    TeachingIntent.QUICK_EXPLANATION: frozenset(),
    TeachingIntent.NEW_TOPIC: frozenset({"board", "lecture", "simulation"}),
    TeachingIntent.FULL_LESSON: frozenset({"board", "lecture", "simulation"}),
    TeachingIntent.CONCEPT_DEEP_DIVE: frozenset({"lecture"}),
    TeachingIntent.WHY_QUESTION: frozenset(),
    TeachingIntent.WORKED_EXAMPLE: frozenset({"compute"}),
    TeachingIntent.SOLVE_PROBLEM: frozenset({"board", "compute"}),
    TeachingIntent.VISUALIZE: frozenset({"board", "simulation"}),
    TeachingIntent.EXPLORE_ELEMENT: frozenset({"board"}),
    TeachingIntent.PRACTICE: frozenset({"study", "compute"}),
    TeachingIntent.CHECK_ANSWER: frozenset({"compute"}),
    TeachingIntent.CONTINUE_LESSON: frozenset({"lecture", "board"}),
    TeachingIntent.EDIT_BOARD: frozenset({"board"}),
}

LAYOUT_INTENTS = frozenset({
    TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON, TeachingIntent.VISUALIZE,
    TeachingIntent.SOLVE_PROBLEM, TeachingIntent.EDIT_BOARD,
})

VISUAL_MUTATIONS = frozenset({
    "add_formula", "add_text", "add_sticky", "add_arrow", "add_shape", "add_flowchart", "add_mermaid_diagram", "add_simulation",
    "add_plot", "add_python_figure", "annotate_selection", "update_element", "set_simulation_params", "highlight_region",
    "apply_board_layout",
})
TEACHING_VISUALS = frozenset({
    "add_formula", "add_text", "add_sticky", "add_arrow", "add_shape", "add_flowchart", "add_mermaid_diagram", "add_simulation", "add_plot", "add_python_figure",
})

_SELECTED_READS = frozenset({"get_selection", "inspect_board_visual", "list_documents", "search_documents"})
_LAYOUT_TOOLS = _SELECTED_READS | TEACHING_VISUALS | {"get_board_state"}
_SCOPED_BOARD_TOOLS = {
    TeachingIntent.QUICK_EXPLANATION: _SELECTED_READS,
    TeachingIntent.WHY_QUESTION: _SELECTED_READS,
    TeachingIntent.CONCEPT_DEEP_DIVE: _SELECTED_READS,
    TeachingIntent.EXPLORE_ELEMENT: _SELECTED_READS,
    TeachingIntent.WORKED_EXAMPLE: _SELECTED_READS,
    TeachingIntent.CHECK_ANSWER: _SELECTED_READS,
    TeachingIntent.NEW_TOPIC: _LAYOUT_TOOLS,
    TeachingIntent.FULL_LESSON: _LAYOUT_TOOLS,
    TeachingIntent.CONTINUE_LESSON: _LAYOUT_TOOLS,
    TeachingIntent.VISUALIZE: _LAYOUT_TOOLS,
}


def is_document_turn(prompt: str, context: dict[str, Any]) -> bool:
    return bool(
        context.get("attachments") or context.get("selectedDocument") or context.get("documentId") or context.get("documentScope")
        or re.search(r"\b(?:pdf|sgk|sach|tai lieu|tep|file)\b", normalize_vietnamese(prompt))
    )


def initial_tool_groups(prompt: str, context: dict[str, Any], intent: TeachingIntent | None = None) -> set[str]:
    normalized = normalize_vietnamese(prompt)
    intent = intent or infer_teaching_intent(prompt, context)
    mentions = {group for group, pattern in INTENTS.items() if re.search(pattern, normalized)}
    groups = set(INTENT_TOOL_GROUPS.get(intent, mentions))
    groups.update(mentions & {"research"})
    if intent != TeachingIntent.QUICK_EXPLANATION:
        groups.update(mentions & {"simulation", "memory", "skills"})
    if intent == TeachingIntent.VISUALIZE and "lecture" in mentions:
        groups.add("lecture")
    if intent == TeachingIntent.VISUALIZE and "simulation" in mentions and "board" not in mentions:
        groups.discard("board")
    if is_document_turn(prompt, context):
        groups.add("board")
    if is_simulation_edit(normalized, context):
        groups.add("simulation")
    if intent in {TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON, TeachingIntent.VISUALIZE} and "study" in mentions:
        groups.add("study")
    if context.get("resumedFromPromptId"):
        groups.update({"study", "compute"})
    if context.get("remainingRequirements"):
        groups.update({"simulation", "study"})
    if context.get("selectionBox") or context.get("selectedIds"):
        groups.add("board")
    if intent == TeachingIntent.AMBIGUOUS and "lecture" in groups:
        groups.add("board")
    return groups


def scoped_tool_group(group: str, intent: TeachingIntent) -> frozenset[str] | None:
    return _SCOPED_BOARD_TOOLS.get(intent) if group == "board" else None


def available_tools(
    schemas: list[dict[str, Any]], groups: set[str], adaptive: bool,
    *, intent: TeachingIntent = TeachingIntent.AMBIGUOUS, expanded: set[str] | None = None,
) -> list[dict[str, Any]]:
    if not adaptive:
        return schemas
    names = set()
    for group in groups:
        scoped = scoped_tool_group(group, intent)
        group_tools = TOOL_GROUPS[group]
        if scoped is not None and not (expanded and group in expanded):
            group_tools = tuple(name for name in group_tools if name in scoped)
        names.update(group_tools)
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
