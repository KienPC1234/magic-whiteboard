"""Pydantic models and validation schemas for the Collaborative AI Whiteboard."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

AuthorType = Literal["student", "agent", "system"]
ElementType = Literal[
    "stroke",
    "highlight",
    "text",
    "formula",
    "shape",
    "arrow",
    "sticky",
    "image",
    "simulation",
    "graph",
    "pdf_page",
    "question_marker",
    "step_group",
]
BackgroundType = Literal["grid", "dotted", "ruled", "blank"]


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def new_id(prefix: str = "el") -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


class Viewport(BaseModel):
    x: float = 0.0
    y: float = 0.0
    zoom: float = Field(default=1.0, ge=0.1, le=8.0)


class BBox(BaseModel):
    x: float
    y: float
    width: float
    height: float


class ElementStyle(BaseModel):
    model_config = ConfigDict(extra="allow")

    strokeColor: str = "#0f172a"
    fillColor: str = "transparent"
    strokeWidth: float = Field(default=2.5, ge=0.5, le=80.0)
    opacity: float = Field(default=1.0, ge=0.05, le=1.0)
    fontSize: float = Field(default=18.0, ge=8.0, le=96.0)
    tool: str | None = None
    dashed: bool = False
    rounded: bool = False


class BoardElement(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = Field(default_factory=lambda: new_id("el"))
    pageId: str
    sessionId: str
    type: ElementType
    author: AuthorType = "student"
    x: float = 0.0
    y: float = 0.0
    width: float = 120.0
    height: float = 40.0
    rotation: float = 0.0
    zIndex: int = 1
    content: str = ""
    mathSource: str | None = None
    shapeType: str | None = None
    points: list[list[float]] | None = None
    style: ElementStyle = Field(default_factory=ElementStyle)
    meta: dict[str, Any] = Field(default_factory=dict)
    parentId: str | None = None
    relatedElementIds: list[str] = Field(default_factory=list)
    locked: bool = False
    hidden: bool = False
    revision: int = 1
    transactionId: str | None = None
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)


class ElementCreate(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str | None = None
    pageId: str | None = None
    type: ElementType
    author: AuthorType = "student"
    x: float = 0.0
    y: float = 0.0
    width: float = 120.0
    height: float = 40.0
    rotation: float = 0.0
    zIndex: int | None = None
    content: str = ""
    mathSource: str | None = None
    shapeType: str | None = None
    points: list[list[float]] | None = None
    style: ElementStyle = Field(default_factory=ElementStyle)
    meta: dict[str, Any] = Field(default_factory=dict)
    parentId: str | None = None
    relatedElementIds: list[str] = Field(default_factory=list)
    locked: bool = False
    hidden: bool = False


class ElementPatch(BaseModel):
    model_config = ConfigDict(extra="allow")

    x: float | None = None
    y: float | None = None
    width: float | None = None
    height: float | None = None
    rotation: float | None = None
    zIndex: int | None = None
    content: str | None = None
    mathSource: str | None = None
    shapeType: str | None = None
    points: list[list[float]] | None = None
    style: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None
    parentId: str | None = None
    relatedElementIds: list[str] | None = None
    locked: bool | None = None
    hidden: bool | None = None


class PageInfo(BaseModel):
    id: str = Field(default_factory=lambda: new_id("page"))
    sessionId: str
    title: str = "Trang 1"
    indexOrder: int = 0
    background: BackgroundType = "grid"
    documentId: str | None = None
    documentPage: int | None = None
    createdAt: str = Field(default_factory=utc_now_iso)


class FolderInfo(BaseModel):
    id: str = Field(default_factory=lambda: new_id("fld"))
    name: str = "Thư mục mới"
    parentId: str | None = None
    color: str = "#2563eb"
    sortOrder: int = 0
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)


class SessionInfo(BaseModel):
    id: str = Field(default_factory=lambda: new_id("sess"))
    title: str = "Phiên học mới"
    subject: str = "Toán học"
    folderId: str | None = None
    activePageId: str | None = None
    viewport: Viewport = Field(default_factory=Viewport)
    selectionIds: list[str] = Field(default_factory=list)
    selectionBox: BBox | None = None
    theme: Literal["light", "dark"] = "light"
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)


class QuestionCreate(BaseModel):
    prompt: str
    actionType: str = "ask"
    pageId: str | None = None
    elementIds: list[str] = Field(default_factory=list)
    bbox: BBox | None = None
    screenshotPath: str | None = None
    contextText: str = ""
    mathSources: list[str] = Field(default_factory=list)


class QuestionRecord(BaseModel):
    id: str = Field(default_factory=lambda: new_id("q"))
    sessionId: str
    pageId: str
    prompt: str
    actionType: str = "ask"
    status: Literal["pending", "processing", "answered", "dismissed"] = "pending"
    elementIds: list[str] = Field(default_factory=list)
    bbox: BBox | None = None
    screenshotPath: str | None = None
    contextText: str = ""
    mathSources: list[str] = Field(default_factory=list)
    agentResponse: str | None = None
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)


def merge_element_patch(previous: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    updated = {**previous, **patch}
    for field in ("style", "meta"):
        value = patch.get(field)
        if isinstance(value, dict):
            updated[field] = {**(previous.get(field) or {}), **value}
    return updated


class BatchActionItem(BaseModel):
    model_config = ConfigDict(extra="allow")

    op: Literal["add", "update", "delete", "move", "focus", "highlight", "answer_question"]
    element: ElementCreate | None = None
    id: str | None = None
    patch: ElementPatch | None = None
    expectedRevision: int | None = Field(default=None, ge=0)
    x: float | None = None
    y: float | None = None
    width: float | None = None
    height: float | None = None
    author: AuthorType = "agent"
    autoPlaceNear: BBox | None = None
    questionId: str | None = None
    response: str | None = None


class BatchRequest(BaseModel):
    sessionId: str | None = None
    pageId: str | None = None
    author: AuthorType = "agent"
    label: str = "Agent action"
    actions: list[BatchActionItem] = Field(default_factory=list)
    transactionId: str | None = None


class TeacherPointer(BaseModel):
    pageId: str
    x: float
    y: float
    label: str = "AI"
    visible: bool = True
    color: str = "#2563eb"


class BoardEvent(BaseModel):
    id: int | None = None
    sessionId: str
    pageId: str
    author: AuthorType
    eventType: str
    transactionId: str | None = None
    elementId: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    createdAt: str = Field(default_factory=utc_now_iso)


# ------------------------------------------------------------------
# Synchronized Lecture Script Models
# ------------------------------------------------------------------
ExplanationLevel = Literal["intuition", "basic", "detailed", "proof", "application", "advanced"]
StepStatus = Literal["unread", "understood", "confusing"]


class ExplanationBlock(BaseModel):
    id: str = Field(default_factory=lambda: new_id("exp"))
    level: ExplanationLevel = "detailed"
    title: str = ""
    content: str
    author: AuthorType = "agent"
    createdAt: str = Field(default_factory=utc_now_iso)


class SimulationActionButton(BaseModel):
    label: str
    target: str = "derivative"
    params: dict[str, float | int | bool | str] = Field(default_factory=dict)


class LectureStep(BaseModel):
    id: str = Field(default_factory=lambda: new_id("lstep"))
    lectureId: str
    stepId: str
    indexOrder: int = 0
    title: str
    narration: str
    formulas: list[str] = Field(default_factory=list)
    elementIds: list[str] = Field(default_factory=list)
    highlightIds: list[str] = Field(default_factory=list)
    focusBBox: BBox | None = None
    simulationState: dict[str, Any] = Field(default_factory=dict)
    simulationActions: list[SimulationActionButton] = Field(default_factory=list)
    thinkingQuestion: str | None = None
    explanations: list[ExplanationBlock] = Field(default_factory=list)
    status: StepStatus = "unread"
    bookmarked: bool = False
    personalNotes: str = ""
    userHighlights: list[dict[str, str]] = Field(default_factory=list)
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)


class LectureStepCreate(BaseModel):
    stepId: str | None = None
    title: str
    narration: str
    formulas: list[str] = Field(default_factory=list)
    elementIds: list[str] = Field(default_factory=list)
    highlightIds: list[str] = Field(default_factory=list)
    focusBBox: BBox | None = None
    simulationState: dict[str, Any] = Field(default_factory=dict)
    simulationActions: list[SimulationActionButton] = Field(default_factory=list)
    thinkingQuestion: str | None = None
    explanations: list[ExplanationBlock] = Field(default_factory=list)


class LectureStepPatch(BaseModel):
    title: str | None = None
    narration: str | None = None
    formulas: list[str] | None = None
    elementIds: list[str] | None = None
    highlightIds: list[str] | None = None
    focusBBox: BBox | None = None
    simulationState: dict[str, Any] | None = None
    simulationActions: list[SimulationActionButton] | None = None
    thinkingQuestion: str | None = None
    status: StepStatus | None = None
    bookmarked: bool | None = None
    personalNotes: str | None = None
    userHighlights: list[dict[str, str]] | None = None


class LectureSelection(BaseModel):
    stepId: str | None = None
    text: str = ""
    actionType: str = "explain"
    updatedAt: str = Field(default_factory=utc_now_iso)


class LectureInfo(BaseModel):
    id: str = Field(default_factory=lambda: new_id("lec"))
    sessionId: str
    pageId: str
    title: str
    subject: str = "Toán học"
    summary: str = ""
    currentStepId: str | None = None
    readingMode: Literal["step", "all"] = "all"
    scrollY: float = 0.0
    lastSelection: LectureSelection | None = None
    createdAt: str = Field(default_factory=utc_now_iso)
    updatedAt: str = Field(default_factory=utc_now_iso)
