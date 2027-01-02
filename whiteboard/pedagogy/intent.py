"""Route clear teaching requests without calling a separate classifier."""

from __future__ import annotations

import re
import unicodedata
from enum import StrEnum
from typing import Any


class TeachingIntent(StrEnum):
    QUICK_EXPLANATION = "QUICK_EXPLANATION"
    NEW_TOPIC = "NEW_TOPIC"
    FULL_LESSON = "FULL_LESSON"
    CONCEPT_DEEP_DIVE = "CONCEPT_DEEP_DIVE"
    WHY_QUESTION = "WHY_QUESTION"
    WORKED_EXAMPLE = "WORKED_EXAMPLE"
    SOLVE_PROBLEM = "SOLVE_PROBLEM"
    VISUALIZE = "VISUALIZE"
    EXPLORE_ELEMENT = "EXPLORE_ELEMENT"
    PRACTICE = "PRACTICE"
    CHECK_ANSWER = "CHECK_ANSWER"
    CONTINUE_LESSON = "CONTINUE_LESSON"
    EDIT_BOARD = "EDIT_BOARD"
    AMBIGUOUS = "AMBIGUOUS"


def normalize_vietnamese(text: str) -> str:
    normalized = unicodedata.normalize("NFD", " ".join(text.casefold().split()))
    return "".join(char for char in normalized if not unicodedata.combining(char)).replace("đ", "d")


_REQUESTS = (
    (TeachingIntent.PRACTICE, r"\b(?:(?:cho|tao|ra|them) (?:minh |em |toi )?(?:(?:it nhat |toi thieu |khoang |tam |moi loai )?(?:\d{1,2}|mot vai|vai|mot|hai|ba|bon|tu|nam|sau|bay|tam|chin|muoi) )?(?:bai (?:tap|tu luyen|thu|tuong tu|khac)|cau hoi (?:luyen tap|on tap))|(?:it nhat |toi thieu |khoang |tam |moi loai )(?:\d{1,2}|mot|hai|ba|bon|tu|nam|sau|bay|tam|chin|muoi) (?:bai (?:tap|tu luyen)|cau hoi(?: luyen tap| on tap)?)|luyen tap them|practice exercise)\b"),
    (TeachingIntent.CHECK_ANSWER, r"\b(?:dung chua|kiem tra (?:dap an|ket qua|bai lam|giup)|cham bai|sai o dau)\b"),
    (TeachingIntent.CONTINUE_LESSON, r"^(?:(?:hay |minh muon )?(?:tiep tuc(?: (?:bai|buoc|phan)(?: .*?)?)?|giang tiep|hoc tiep)|(?:sang|qua) (?:buoc|phan) tiep theo)[.!? ]*$"),
    (TeachingIntent.FULL_LESSON, r"\b(?:day|giang|trinh bay|giai thich|hoc)\b.{0,42}\b(?:ca chuong|toan bo(?: chuong| bai)|tron ven|day du tu dau den cuoi)\b"),
    (TeachingIntent.EDIT_BOARD, r"\b(?:(?:sap xep|xep|bo tri|can chinh|don) lai\b.{0,24}\b(?:bang|trang|cac khoi)|reorganize (?:this |the )?(?:board|page))\b"),
    (TeachingIntent.EDIT_BOARD, r"\b(?:(?:thiet ke|trinh bay|dan trang) lai\b.{0,24}\b(?:bang|trang|bo cuc)|redesign (?:this |the )?(?:board|page))\b"),
    (TeachingIntent.EDIT_BOARD, r"\b(?:(?:ghi|viet|them)\b.{0,32}\b(?:len|tren) bang|(?:sua|xoa|di chuyen|doi mau|thu nho|phong to)\b.{0,24}\b(?:doi tuong|ghi chu|cong thuc|duong|tren bang)|(?:them|tao|xoa|doi ten|doi nen|sua)\b.{0,28}\btrang|giai tiep tren bang|ve them)\b"),
    (TeachingIntent.EDIT_BOARD, r"\b(?:ve|them|chen|draw|add|insert)\b.{0,24}\b(?:mui ten|arrow)\b"),
    (TeachingIntent.EDIT_BOARD, r"\b(?:doi mau|doi kich thuoc|phong to|thu nho|di chuyen|xoa|noi)\b.{0,28}\b(?:khoi|phan tu|hinh|do thi|chu|nut|doi tuong)\b"),
    (TeachingIntent.NEW_TOPIC, r"\b(?:day (?:minh|em|toi) (?:ve |hoc )?|giang (?:bai|ve|cho (?:minh|em|toi))|hoc\b.{0,40}\btu dau|teach me)\b"),
    (TeachingIntent.WHY_QUESTION, r"^(?:(?:minh muon biet|giai thich) )?(?:tai sao|vi sao|sao (?!chep\b)|why)\b"),
    (TeachingIntent.VISUALIZE, r"\b(?:(?:ve|chen|tao|hien thi) (?:minh |giup minh |mot )?(?:do thi|hinh|so do|mo phong)|(?:bang|qua) (?:hinh ve|do thi|mo phong)|minh hoa|visualize|plot|mermaid)\b"),
    (TeachingIntent.WORKED_EXAMPLE, r"\b(?:vi du (?:mau|thuc te|thu)|(?:cho|lay|xem) (?:minh |em |toi )*(?:(?:\d{1,2}|mot|hai|ba|bon|nam|vai) )*(?:vi du|loi giai)|giai bang cach khac|worked example)\b"),
    (TeachingIntent.CONCEPT_DEEP_DIVE, r"\b(?:chua hieu|giai thich (?:ky|sau|ro hon|de hieu hon|tung buoc)|giang (?:ky|chi tiet)|chung minh|phai lam the nao)\b"),
    (TeachingIntent.SOLVE_PROBLEM, r"\b(?:giai (?:het|chi tiet|luon|(?:giup|ho) (?:minh|em)?|bai|phuong trinh|he phuong trinh)|loi giai day du|solve)\b|^(?:(?:hay |giup (?:minh|em) |tinh giup (?:minh|em) ))?(?:tinh\s+(?!chat\b)|tim\s+(?:gia tri|nghiem)\b)"),
    (TeachingIntent.QUICK_EXPLANATION, r"\b(?:la gi|nghia la sao|the nao la|dinh nghia|ngan gon|tom tat|what is)\b"),
)

_CONTEXT_INTENTS = {
    "solve_next": TeachingIntent.EDIT_BOARD,
    "solve_problem": TeachingIntent.SOLVE_PROBLEM,
    "practice": TeachingIntent.PRACTICE,
    "write_to_board": TeachingIntent.EDIT_BOARD,
    "check_answer": TeachingIntent.CHECK_ANSWER,
    "find_error": TeachingIntent.CHECK_ANSWER,
    "change_params": TeachingIntent.EDIT_BOARD,
}

_NEGATED_ACTION = re.compile(r"\b(?:dung|khong|chua)\s+(?:(?:can|muon|voi)\s+)?$")
_ACTION_INTENTS = {
    TeachingIntent.PRACTICE, TeachingIntent.EDIT_BOARD, TeachingIntent.SOLVE_PROBLEM,
    TeachingIntent.NEW_TOPIC, TeachingIntent.FULL_LESSON, TeachingIntent.VISUALIZE,
}

_SIMULATION_EDIT = re.compile(
    r"^(?:(?:hay|giup minh) )?(?:them|doi|tang|giam|giam toc|lam cham|thu|giu nguyen)\b"
)


def is_simulation_edit(normalized: str, context: dict[str, Any]) -> bool:
    if context.get("actionType") == "change_params":
        return True
    if not _SIMULATION_EDIT.search(normalized):
        return False
    if re.search(r"\b(?:tiep tuyen|cat tuyen|doi mau duong cong|khoi luong vat|giu nguyen hinh)\b", normalized):
        return True
    return bool(context.get("activeSimStates") and re.search(
        r"\b(?:doi mau no|gap doi|lam cham|tham so|van toc|trong luc|thu voi am|doi so lieu|thay doi so lieu)\b", normalized
    ))


def _starts_named_topic(prompt: str, normalized: str, context: dict[str, Any]) -> bool:
    if context.get("startLearning") is not True or context.get("attachments") or "?" in prompt:
        return False
    if re.match(r"^(?:(?:minh|em|toi) )?muon (?:hoc|hieu|tim hieu)\s+\S", normalized):
        return True
    if re.search(r"\b(?:xin chao|chao ban|giup|minh|em|toi|lam sao|the nao|bao nhieu|co phai|duoc khong|dung khong)\b", normalized):
        return False
    return bool(re.fullmatch(r"[a-z0-9]+(?:[ -][a-z0-9]+){0,11}[.!]?", normalized))


def infer_teaching_intent(prompt: str, context: dict[str, Any]) -> TeachingIntent:
    if context.get("resumedFromPromptId") or context.get("originalGoal"):
        return TeachingIntent.CONTINUE_LESSON
    action = context.get("actionType")
    if isinstance(action, str) and action in _CONTEXT_INTENTS:
        return _CONTEXT_INTENTS[action]
    normalized = normalize_vietnamese(prompt)
    if context.get("lectureId") and normalized.rstrip(".!? ") in {"tiep di", "quay lai buoc truoc"}:
        return TeachingIntent.CONTINUE_LESSON
    if is_simulation_edit(normalized, context):
        return TeachingIntent.EDIT_BOARD
    if re.match(r"^(?:hay )?ve\s+(?:[yx]\s*=|f\s*\(\s*x\s*\)\s*=)", normalized):
        return TeachingIntent.VISUALIZE
    if re.match(r"^(?:hay )?(?:doi (?:lai )?mau|xoa (?:khoi|duong|hinh) vua)\b", normalized):
        return TeachingIntent.EDIT_BOARD
    if re.fullmatch(r"(?:xin chao|chao ban|hello|hi)[.! ]*", normalized):
        return TeachingIntent.QUICK_EXPLANATION
    if re.search(r"\b(?:goi y thoi|dung giai het|cho minh tu lam)\b", normalized):
        return TeachingIntent.CONCEPT_DEEP_DIVE
    if context.get("lessonWorkspace"):
        full_pattern = next(pattern for intent, pattern in _REQUESTS if intent is TeachingIntent.FULL_LESSON)
        return TeachingIntent.FULL_LESSON if re.search(full_pattern, normalized) else TeachingIntent.NEW_TOPIC
    for intent, pattern in _REQUESTS:
        candidate = re.search(pattern, normalized)
        if candidate is None:
            continue
        if intent in _ACTION_INTENTS and _NEGATED_ACTION.search(normalized[:candidate.start()]):
            continue
        return intent
    if context.get("inlineBoard") or context.get("selectedIds") or context.get("selectionBox") or context.get("highlightedText"):
        return TeachingIntent.EXPLORE_ELEMENT
    if _starts_named_topic(prompt, normalized, context):
        return TeachingIntent.NEW_TOPIC
    return TeachingIntent.AMBIGUOUS


INTENT_GUIDANCE = {
    TeachingIntent.QUICK_EXPLANATION: "Give the definition or main point directly. Add a short example if useful. Skip lectures and exercises for lookup questions.",
    TeachingIntent.NEW_TOPIC: "Organize around concrete questions and use as many steps as the difficulty warrants. Create a lecture for a topic with several parts. Start with the main idea and a useful formula, diagram, or plot. Outline later sections in the summary when helpful.",
    TeachingIntent.FULL_LESSON: "Give a brief outline and cover the requested sections. Put key formulas and visuals on the board and explanations in the steps. Pause only when the learner requests interaction or needs to choose a direction.",
    TeachingIntent.CONCEPT_DEEP_DIVE: "Expand the exact point under discussion. Change the example or representation if the learner is still stuck. Save the explanation to the current step when asked and retain the rest of the lecture.",
    TeachingIntent.WHY_QUESTION: "Explain the specific reason for the concept or operation. Refer to the selected expression and the previous step when available. Add a requested visual to the current lesson.",
    TeachingIntent.WORKED_EXAMPLE: "Give a worked example or model solution for the point being taught. Keep it in the current lesson.",
    TeachingIntent.SOLVE_PROBLEM: "Solve the current problem and justify its main steps. Stop before the answer if the learner asked only for a hint. Use the board for key steps or visuals when useful.",
    TeachingIntent.VISUALIZE: "Choose the best visual primitive: matter-scene (custom 2D mechanics, springs, inclines, collisions, drag/throw), mafs-scene (vectors, draggable points, Cartesian geometry), function-plot (asymptotes, implicit/parametric curves, live tangents), plotly-chart (interactive 3D, heatmaps, contours, WebGL), add_plot (discrete/bar/time-series only), add_mermaid_diagram (flows, state/ER/class/mindmap), or data-table/step-sequence/formula-explorer. Label quantities and notable points and give a short instruction for reading it.",
    TeachingIntent.EXPLORE_ELEMENT: "Use the selected object and its related step. Prefer an inline answer near the selection. Make persistent notes or edits only when asked.",
    TeachingIntent.PRACTICE: "Use create_exercise for practice tied to the current topic at the right difficulty, with a verifiable answer. Give one exercise if the learner asked for one. Let them work on paper and submit a short answer. Hold back the solution.",
    TeachingIntent.CHECK_ANSWER: "Verify with a math tool when appropriate. If the learner gave only the result, report whether it checks out and offer a way to check it. Point to an error in a specific step only if that step is visible. Ask briefly if notation is ambiguous.",
    TeachingIntent.CONTINUE_LESSON: "Resume the unfinished section or question using the current lecture and the learner's answer. Advance one meaningful part and preserve existing content.",
    TeachingIntent.EDIT_BOARD: "Make only the requested edits. Use the selected or clearly referenced existing object. For a graph or simulation, read its state and update the current instance. Ask which object only when several plausible targets remain. Preserve the learner's work unless they ask to change it.",
    TeachingIntent.AMBIGUOUS: "Infer the scope from the question and conversation. Answer short questions directly and use the board where a visual or spatial layout helps. Ask for clarification only if essential information is missing.",
}


def build_intent_directive(intent: TeachingIntent, prompt: str) -> str:
    lines = [f"[TEACHING SCOPE] {intent.value}", INTENT_GUIDANCE[intent]]
    normalized = normalize_vietnamese(prompt)
    if re.search(r"\b(?:ngan gon|noi gon|vai dong|mot cau|briefly)\b", normalized):
        lines.append("The learner asked for brevity. Lead with the main point and keep supporting details short.")
    if re.search(r"\b(?:mat goc|co ban nhat|lan dau hoc|tu dau)\b", normalized):
        lines.append("Build the foundations with a small example. Explain notation on first use and progress from intuition to the formula.")
    return "\n".join(lines)
