"""Preserve editable learning notes alongside projections of structured SQLite records."""

from __future__ import annotations

import os
import re
import tempfile
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import Lock

from .context import MEMORY_DIR, MEMORY_FILES
from .db import WhiteboardDB

_memory_lock = Lock()
_memory_labels = dict(MEMORY_FILES)
_generated_block = re.compile(
    r"\n\n<!-- whiteboard:learning:v1 ([0-9a-f]{64}) -->\n(.*?)\n<!-- /whiteboard:learning -->\n\Z",
    re.DOTALL,
)


def _split_memory(content: str) -> tuple[str, str]:
    start = content.rfind("\n\n<!-- whiteboard:learning:v1 ")
    match = _generated_block.match(content, max(start, 0))
    if match and sha256(match[2].encode()).hexdigest() == match[1]:
        return content[:match.start()], match[0]
    # Existing files and externally edited projections are both treated as notes.
    return content, ""


def _read_memory_path(path: Path) -> str | None:
    try:
        return path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        return None


def read_memory(filename: str) -> str | None:
    if filename not in _memory_labels:
        raise ValueError(f"Invalid memory file: {filename}")
    return _read_memory_path(MEMORY_DIR / filename)


def _replace_memory(path: Path, content: str) -> None:
    if _read_memory_path(path) == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as tmp:
        temp_path = Path(tmp.name)
        try:
            tmp.write(content.encode("utf-8"))
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def write_memory(filename: str, content: str) -> str:
    if filename not in _memory_labels:
        raise ValueError(f"Invalid memory file: {filename}")
    path = MEMORY_DIR / filename
    with _memory_lock:
        notes, _ = _split_memory(content)
        _, projection = _split_memory(_read_memory_path(path) or "")
        updated = notes + projection
        _replace_memory(path, updated)
    return updated


def sync_memory_markdown(db: WhiteboardDB) -> None:
    """Export structured records while preserving all existing unmarked content."""
    with _memory_lock:
        for filename, markdown in _render_projections(db).items():
            path = MEMORY_DIR / filename
            notes, _ = _split_memory(_read_memory_path(path) or "")
            digest = sha256(markdown.encode()).hexdigest()
            projection = f"\n\n<!-- whiteboard:learning:v1 {digest} -->\n{markdown}\n<!-- /whiteboard:learning -->\n"
            _replace_memory(path, notes + projection)


def _render_projections(db: WhiteboardDB) -> dict[str, str]:
    today = datetime.now(UTC).date().isoformat()

    profile = db.get_learner_profile()
    mastery = db.list_topic_mastery()
    reviews = db.list_review_items()

    goals_md = "\n".join(f"- {g}" for g in profile["goals"]) if profile["goals"] else "- (Chưa khai báo)"
    subjects_rows = "\n".join(f"| {s} | Đang theo dõi | |" for s in profile["subjects"]) or "| Toán học | Chưa đánh giá | |"
    learner_profile = (
        f"# Hồ sơ người học (Learner Profile)\n\n"
        f"Cập nhật lần cuối: {today}\n\n"
        f"## Thông tin chung\n"
        f"- Ngôn ngữ học tập ưu tiên: Tiếng Việt tự nhiên, rõ ràng.\n"
        f"- Phong cách giải thích ưa thích: {profile['preferredStyle']}\n\n"
        f"## Mục tiêu học tập\n{goals_md}\n\n"
        f"## Môn học trọng tâm\n"
        f"| Môn học | Trạng thái | Ghi chú |\n"
        f"| :--- | :--- | :--- |\n"
        f"{subjects_rows}\n"
    )

    progress_rows = (
        "\n".join(
            f"| {m['subject']} | {m['topic']} | {m['level']}/5 | {(m['updatedAt'] or '')[:10]} | {m['evidence'] or '-'} |"
            for m in mastery
        )
        if mastery
        else "| (Chưa có dữ liệu) | | | | |"
    )
    learning_progress = (
        f"# Tiến độ học tập (Learning Progress)\n\n"
        f"Cập nhật lần cuối: {today}\n\n"
        f"| Môn học | Chủ đề | Mức độ (0-5) | Cập nhật | Bằng chứng đánh giá |\n"
        f"| :--- | :--- | :--- | :--- | :--- |\n"
        f"{progress_rows}\n"
    )

    gaps = [m for m in mastery if m["level"] <= 2]
    gaps_md = (
        "\n".join(f"- **{g['subject']} - {g['topic']}** (Mức {g['level']}/5): {g['evidence'] or 'Cần củng cố thêm'}" for g in gaps)
        if gaps
        else "- Chưa ghi nhận lỗ hổng kiến thức nào."
    )
    knowledge_gaps = f"# Lỗ hổng kiến thức (Knowledge Gaps)\n\nCập nhật lần cuối: {today}\n\n{gaps_md}\n"

    mistakes = [r for r in reviews if r["mistakeNotes"].strip()]
    mistakes_md = (
        "\n".join(f"- **{r['subject']} - {r['topic']}**: {r['mistakeNotes']}" for r in mistakes)
        if mistakes
        else "- Chưa ghi nhận lỗi sai lặp lại nào."
    )
    mistakes_content = f"# Lỗi sai thường gặp (Mistakes)\n\nCập nhật lần cuối: {today}\n\n{mistakes_md}\n"

    review_rows = (
        "\n".join(
            f"| {r['subject']} | {r['topic']} | {(r['updatedAt'] or '')[:10]} | {r['dueDate']} | {r['intervalDays']} | {r['lastResult']} |"
            for r in reviews
        )
        if reviews
        else "| (Chưa có dữ liệu) | | | | | |"
    )
    review_schedule = (
        f"# Lịch ôn tập ngắt quãng (Spaced Repetition Schedule)\n\n"
        f"Cập nhật lần cuối: {today}\n\n"
        f"| Môn học | Chủ đề | Lần ôn gần nhất | Lần ôn tiếp theo | Khoảng cách (ngày) | Kết quả gần nhất |\n"
        f"| :--- | :--- | :--- | :--- | :--- | :--- |\n"
        f"{review_rows}\n"
    )
    return {
        "learner-profile.md": learner_profile,
        "learning-progress.md": learning_progress,
        "knowledge-gaps.md": knowledge_gaps,
        "mistakes.md": mistakes_content,
        "review-schedule.md": review_schedule,
    }
