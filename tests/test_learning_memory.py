from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from whiteboard import learning_sync
from whiteboard.db import WhiteboardDB


def test_memory_keeps_manual_text_and_survives_repeat_sync_and_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(learning_sync, "MEMORY_DIR", tmp_path)
    path = tmp_path / "learner-profile.md"
    original = "# Hồ sơ riêng\r\n\r\nGiải thích bằng đồ thị trước.\r\n".encode()
    path.write_bytes(original)
    db_path = tmp_path / "learning.db"
    db = WhiteboardDB(db_path)
    learning_sync.sync_memory_markdown(db)
    assert path.read_bytes().startswith(original)
    assert (tmp_path / "review-schedule.md").is_file()
    # Treat an edited generated block as custom text and preserve it on every later run.
    path.write_bytes(path.read_bytes().replace(b"Learner Profile", b"Customized profile"))
    learning_sync.sync_memory_markdown(WhiteboardDB(db_path))
    snapshot = path.read_bytes()
    assert b"Customized profile" in snapshot
    learning_sync.sync_memory_markdown(WhiteboardDB(db_path))
    assert path.read_bytes() == snapshot


def test_synchronization_and_separate_note_writes_can_overlap(tmp_path, monkeypatch):
    monkeypatch.setattr(learning_sync, "MEMORY_DIR", tmp_path)
    db = WhiteboardDB(tmp_path / "learning.db")
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [
            pool.submit(learning_sync.write_memory, "mistakes.md", "Ghi chú của AI"),
            pool.submit(learning_sync.write_memory, "knowledge-gaps.md", "Ghi chú của mình"),
            *(pool.submit(learning_sync.sync_memory_markdown, db) for _ in range(4)),
        ]
        for future in futures:
            future.result(timeout=5)
    for name, note in (("mistakes.md", "Ghi chú của AI"), ("knowledge-gaps.md", "Ghi chú của mình")):
        content = learning_sync.read_memory(name)
        assert content is not None and note in content
        assert content.count("<!-- /whiteboard:learning -->") == 1
        assert learning_sync.write_memory(name, content) == content


def test_failed_atomic_replace_leaves_note_readable_and_cleans_tempfile(tmp_path, monkeypatch):
    monkeypatch.setattr(learning_sync, "MEMORY_DIR", tmp_path)
    db = WhiteboardDB(tmp_path / "learning.db")
    learning_sync.write_memory("learner-profile.md", "Ghi chú bền vững")

    def fail_replace(src: Path, target: Path) -> None:
        raise PermissionError(target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", fail_replace)
        with pytest.raises(PermissionError):
            learning_sync.sync_memory_markdown(db)

    assert learning_sync.read_memory("learner-profile.md") == "Ghi chú bền vững"
    assert not list(tmp_path.glob(".learner-profile.md.*"))
    learning_sync.sync_memory_markdown(db)
    assert "Ghi chú bền vững" in learning_sync.read_memory("learner-profile.md")
