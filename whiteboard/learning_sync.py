"""One-way synchronization from structured SQLite learning tables to `memory/*.md`."""

from __future__ import annotations

from datetime import UTC, datetime

from .context import MEMORY_DIR
from .db import WhiteboardDB


def sync_memory_markdown(db: WhiteboardDB) -> None:
    """Export SQLite learner profile, mastery, gaps, mistakes, and SRS schedule to `memory/*.md`."""
    MEMORY_DIR.mkdir(parents=True, exist_ok=True)
    today = datetime.now(UTC).date().isoformat()

    profile = db.get_learner_profile()
    mastery = db.list_topic_mastery()
    reviews = db.list_review_items()

    goals_md = "\n".join(f"- {g}" for g in profile["goals"]) if profile["goals"] else "- (Chưa khai báo)"
    subjects_rows = "\n".join(f"| {s} | Đang theo dõi | |" for s in profile["subjects"]) or "| Toán học | Chưa đánh giá | |"
    (MEMORY_DIR / "learner-profile.md").write_text(
        f"# Hồ sơ người học (Learner Profile)\n\n"
        f"Cập nhật lần cuối: {today}\n\n"
        f"## Thông tin chung\n"
        f"- Ngôn ngữ học tập ưu tiên: Tiếng Việt tự nhiên, rõ ràng.\n"
        f"- Phong cách giải thích ưa thích: {profile['preferredStyle']}\n\n"
        f"## Mục tiêu học tập\n{goals_md}\n\n"
        f"## Môn học trọng tâm\n"
        f"| Môn học | Trạng thái | Ghi chú |\n"
        f"| :--- | :--- | :--- |\n"
        f"{subjects_rows}\n",
        encoding="utf-8",
    )

    progress_rows = (
        "\n".join(
            f"| {m['subject']} | {m['topic']} | {m['level']}/5 | {(m['updatedAt'] or '')[:10]} | {m['evidence'] or '-'} |"
            for m in mastery
        )
        if mastery
        else "| (Chưa có dữ liệu) | | | | |"
    )
    (MEMORY_DIR / "learning-progress.md").write_text(
        f"# Tiến độ học tập (Learning Progress)\n\n"
        f"Cập nhật lần cuối: {today}\n\n"
        f"| Môn học | Chủ đề | Mức độ (0-5) | Cập nhật | Bằng chứng đánh giá |\n"
        f"| :--- | :--- | :--- | :--- | :--- |\n"
        f"{progress_rows}\n",
        encoding="utf-8",
    )

    gaps = [m for m in mastery if m["level"] <= 2]
    gaps_md = (
        "\n".join(f"- **{g['subject']} - {g['topic']}** (Mức {g['level']}/5): {g['evidence'] or 'Cần củng cố thêm'}" for g in gaps)
        if gaps
        else "- Chưa ghi nhận lỗ hổng kiến thức nào."
    )
    (MEMORY_DIR / "knowledge-gaps.md").write_text(
        f"# Lỗ hổng kiến thức (Knowledge Gaps)\n\nCập nhật lần cuối: {today}\n\n{gaps_md}\n",
        encoding="utf-8",
    )

    mistakes = [r for r in reviews if r["mistakeNotes"].strip()]
    mistakes_md = (
        "\n".join(f"- **{r['subject']} - {r['topic']}**: {r['mistakeNotes']}" for r in mistakes)
        if mistakes
        else "- Chưa ghi nhận lỗi sai lặp lại nào."
    )
    (MEMORY_DIR / "mistakes.md").write_text(
        f"# Lỗi sai thường gặp (Mistakes)\n\nCập nhật lần cuối: {today}\n\n{mistakes_md}\n",
        encoding="utf-8",
    )

    review_rows = (
        "\n".join(
            f"| {r['subject']} | {r['topic']} | {(r['updatedAt'] or '')[:10]} | {r['dueDate']} | {r['intervalDays']} | {r['lastResult']} |"
            for r in reviews
        )
        if reviews
        else "| (Chưa có dữ liệu) | | | | | |"
    )
    (MEMORY_DIR / "review-schedule.md").write_text(
        f"# Lịch ôn tập ngắt quãng (Spaced Repetition Schedule)\n\n"
        f"Cập nhật lần cuối: {today}\n\n"
        f"| Môn học | Chủ đề | Lần ôn gần nhất | Lần ôn tiếp theo | Khoảng cách (ngày) | Kết quả gần nhất |\n"
        f"| :--- | :--- | :--- | :--- | :--- | :--- |\n"
        f"{review_rows}\n",
        encoding="utf-8",
    )
