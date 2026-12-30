"""Reproducible performance benchmark for WhiteboardDB and spatial layout helpers.

Uses isolated TemporaryDirectory SQLite databases and never touches production data.
Measures warmup-adjusted median & P95 latencies, payload sizes, and peak memory
via ``tracemalloc`` across 100, 500, 1000, and 5000 elements.

Run with:
    uv run python scripts/benchmark_whiteboard.py
"""

from __future__ import annotations

import json
import math
import sqlite3
import statistics
import sys
import tempfile
import time
import tracemalloc
from collections.abc import Callable
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from whiteboard.db import WhiteboardDB
from whiteboard.layout import find_free_spot
from whiteboard.models import (
    BatchActionItem,
    BBox,
    BoardElement,
    ElementCreate,
    ElementStyle,
)

BOARD_SIZES = (100, 500, 1000, 5000)
ADD_SAMPLE_COUNT = 30
BATCH_SIZE = 50
BATCH_RUNS = 5
READ_WARMUP = 3
READ_RUNS = 20
UNDO_REDO_RUNS = 10
LAYOUT_WARMUP = 2
LAYOUT_RUNS = 20
CHAT_TURNS = 200
CHAT_LIMIT = 120
CHAT_HISTORY_LIMIT = 6
CHAT_RUNS = 30


def _percentile(samples: list[float], pct: float) -> float:
    if not samples:
        return 0.0
    ordered = sorted(samples)
    if len(ordered) == 1:
        return ordered[0]
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[low]
    weight = rank - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def _stats_ms(samples: list[float]) -> dict[str, float]:
    return {
        "median": statistics.median(samples) if samples else 0.0,
        "p95": _percentile(samples, 95.0),
    }


def _measure_ms_and_peak_kb(fn: Callable[[], Any]) -> tuple[float, float, Any]:
    tracemalloc.start()
    start = time.perf_counter()
    result = fn()
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return elapsed_ms, peak_bytes / 1024.0, result


def _time_ms(fn: Callable[[], Any]) -> float:
    start = time.perf_counter()
    fn()
    return (time.perf_counter() - start) * 1000.0


def _grid_position(index: int, cols: int) -> tuple[float, float]:
    col = index % cols
    row = index // cols
    return (100.0 + col * 210.0, 100.0 + row * 110.0)


def _make_element_payload(index: int, cols: int, author: str = "agent") -> ElementCreate:
    x, y = _grid_position(index, cols)
    kind_idx = index % 5
    if kind_idx == 0:
        return ElementCreate(
            type="text",
            author=author,  # type: ignore[arg-type]
            x=x,
            y=y,
            width=180.0,
            height=72.0,
            content=f"Bước {index}: Giải thích đạo hàm của hàm số f(x) = x² + {index}x.",
            style=ElementStyle(fontSize=16.0, strokeColor="#0f172a"),
        )
    if kind_idx == 1:
        return ElementCreate(
            type="formula",
            author=author,  # type: ignore[arg-type]
            x=x,
            y=y,
            width=180.0,
            height=68.0,
            content=f"f'(x) = 2x + {index}",
            mathSource=f"f'(x) = 2x + {index}",
            style=ElementStyle(fontSize=18.0, strokeColor="#1d4ed8"),
        )
    if kind_idx == 2:
        return ElementCreate(
            type="shape",
            author=author,  # type: ignore[arg-type]
            x=x,
            y=y,
            width=170.0,
            height=80.0,
            shapeType="rect",
            content=f"Khối {index}",
            style=ElementStyle(strokeColor="#2563eb", fillColor="#eff6ff", strokeWidth=2.0),
        )
    if kind_idx == 3:
        points = [[x + step * 18.0, y + 30.0 + 14.0 * math.sin(step * 0.7)] for step in range(10)]
        return ElementCreate(
            type="stroke",
            author="student",
            x=x,
            y=y,
            width=162.0,
            height=60.0,
            points=points,
            style=ElementStyle(strokeColor="#0f172a", strokeWidth=2.5),
        )
    return ElementCreate(
        type="sticky",
        author=author,  # type: ignore[arg-type]
        x=x,
        y=y,
        width=180.0,
        height=76.0,
        content=f"Lưu ý #{index}: Kiểm tra điều kiện xác định trước khi biến đổi.",
        style=ElementStyle(fillColor="#fef9c3", strokeColor="#ca8a04"),
    )


def _populate_board(db: WhiteboardDB, session_id: str, page_id: str, count: int) -> None:
    """Populate a board deterministically.

    For boards <= 1000 elements, insert individually so transaction history matches
    realistic usage. For larger boards (e.g. 5000), insert in atomic batches of 100
    to keep benchmark runtime bounded.
    """
    cols = max(1, math.ceil(math.sqrt(count)))
    if count <= 1000:
        for idx in range(count):
            db.add_element(
                session_id,
                page_id,
                _make_element_payload(idx, cols),
                record_transaction=True,
            )
        return

    chunk_size = 100
    for start in range(0, count, chunk_size):
        end = min(count, start + chunk_size)
        actions = [
            BatchActionItem(op="add", element=_make_element_payload(idx, cols), author="agent")
            for idx in range(start, end)
        ]
        db.apply_batch_atomic(session_id, page_id, actions, author="agent", label=f"seed_{start}")


def _benchmark_get_elements_breakdown(
    db: WhiteboardDB,
    page_id: str,
    warmup: int,
    runs: int,
) -> dict[str, Any]:
    for _ in range(warmup):
        db.get_elements(page_id)

    db_query_times: list[float] = []
    json_decode_times: list[float] = []
    model_build_times: list[float] = []
    total_times: list[float] = []

    for _ in range(runs):
        t0 = time.perf_counter()
        with db._lock, db._connect() as conn:
            rows = conn.execute(
                "SELECT data_json FROM elements WHERE page_id = ? AND deleted = 0 ORDER BY z_index ASC",
                (page_id,),
            ).fetchall()
        t1 = time.perf_counter()
        decoded = [json.loads(r[0]) for r in rows]
        t2 = time.perf_counter()
        _ = [BoardElement(**item) for item in decoded]
        t3 = time.perf_counter()

        db_query_times.append((t1 - t0) * 1000.0)
        json_decode_times.append((t2 - t1) * 1000.0)
        model_build_times.append((t3 - t2) * 1000.0)

        total_times.append(_time_ms(lambda: db.get_elements(page_id)))

    _, peak_kb, elements = _measure_ms_and_peak_kb(lambda: db.get_elements(page_id))
    payload_bytes = len(
        json.dumps([el.model_dump() for el in elements], ensure_ascii=False).encode("utf-8")
    )

    return {
        "db_query": _stats_ms(db_query_times),
        "json_decode": _stats_ms(json_decode_times),
        "model_build": _stats_ms(model_build_times),
        "total": _stats_ms(total_times),
        "peak_kb": peak_kb,
        "payload_kb": payload_bytes / 1024.0,
        "elements": elements,
    }


def benchmark_board_size(size: int) -> dict[str, Any]:
    cols = max(1, math.ceil(math.sqrt(size)))
    read_runs = 8 if size >= 5000 else READ_RUNS
    layout_runs = 5 if size >= 5000 else LAYOUT_RUNS
    add_samples = 15 if size >= 5000 else ADD_SAMPLE_COUNT
    batch_runs = 3 if size >= 5000 else BATCH_RUNS
    undo_redo_runs = 5 if size >= 5000 else UNDO_REDO_RUNS

    with tempfile.TemporaryDirectory(prefix=f"wb_bench_{size}_") as tmp_dir:
        db_path = Path(tmp_dir) / "bench.db"
        db = WhiteboardDB(db_path=db_path)
        session = db.create_session(title=f"Bench {size}", subject="Toán học")
        page_id = session.activePageId or db.list_pages(session.id)[0].id

        _populate_board(db, session.id, page_id, size)

        # 1. get_elements breakdown + payload + peak memory
        read_info = _benchmark_get_elements_breakdown(db, page_id, READ_WARMUP, read_runs)
        elements: list[BoardElement] = read_info["elements"]

        # 2. find_free_spot on crowded board (anchor right in the dense center)
        center_row = cols // 2
        center_col = cols // 2
        cx, cy = _grid_position(center_row * cols + center_col, cols)
        center_anchor = BBox(x=cx, y=cy, width=180.0, height=76.0)
        for _ in range(LAYOUT_WARMUP):
            find_free_spot(elements, 220.0, 96.0, anchor=center_anchor, padding=24.0)
        layout_times: list[float] = []
        found_spot = (0.0, 0.0)
        for _ in range(layout_runs):
            start = time.perf_counter()
            found_spot = find_free_spot(elements, 220.0, 96.0, anchor=center_anchor, padding=24.0)
            layout_times.append((time.perf_counter() - start) * 1000.0)
        _, layout_peak_kb, _ = _measure_ms_and_peak_kb(
            lambda: find_free_spot(elements, 220.0, 96.0, anchor=center_anchor, padding=24.0)
        )

        # 3. undo_last & redo_last
        undo_times: list[float] = []
        redo_times: list[float] = []
        for _ in range(undo_redo_runs):
            undo_times.append(_time_ms(lambda: db.undo_last(session.id, page_id=page_id)))
            redo_times.append(_time_ms(lambda: db.redo_last(session.id, page_id=page_id)))

        # 4. apply_batch_atomic (50 adds per batch), undoing between runs
        batch_totals: list[float] = []
        for run_idx in range(batch_runs):
            base = size + run_idx * BATCH_SIZE
            actions = [
                BatchActionItem(
                    op="add",
                    element=_make_element_payload(base + i, cols),
                    author="agent",
                )
                for i in range(BATCH_SIZE)
            ]
            batch_totals.append(
                _time_ms(
                    lambda acts=actions, idx=run_idx: db.apply_batch_atomic(
                        session.id,
                        page_id,
                        acts,
                        author="agent",
                        label=f"bench_batch_{idx}",
                    )
                )
            )
            db.undo_last(session.id, page_id=page_id)

        # 5. add_element (individual transactions)
        add_times: list[float] = []
        for i in range(add_samples):
            payload = _make_element_payload(size + i, cols)
            add_times.append(
                _time_ms(
                    lambda p=payload: db.add_element(
                        session.id,
                        page_id,
                        p,
                        record_transaction=True,
                    )
                )
            )

        db_size_kb = db_path.stat().st_size / 1024.0 if db_path.exists() else 0.0
        batch_stats = _stats_ms(batch_totals)

        return {
            "size": size,
            "add": _stats_ms(add_times),
            "batch_total": batch_stats,
            "batch_per_op_median": batch_stats["median"] / BATCH_SIZE,
            "batch_per_op_p95": batch_stats["p95"] / BATCH_SIZE,
            "get_db_query": read_info["db_query"],
            "get_json_decode": read_info["json_decode"],
            "get_model_build": read_info["model_build"],
            "get_total": read_info["total"],
            "get_peak_kb": read_info["peak_kb"],
            "payload_kb": read_info["payload_kb"],
            "undo": _stats_ms(undo_times),
            "redo": _stats_ms(redo_times),
            "find_spot": _stats_ms(layout_times),
            "find_spot_peak_kb": layout_peak_kb,
            "found_spot": found_spot,
            "db_size_kb": db_size_kb,
        }


def benchmark_chat_history() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="wb_bench_chat_") as tmp_dir:
        db_path = Path(tmp_dir) / "chat_bench.db"
        db = WhiteboardDB(db_path=db_path)
        session = db.create_session(title="Chat Bench", subject="Toán học")

        last_user_id = ""
        for turn in range(CHAT_TURNS):
            req_id = f"req_{turn:04d}"
            user_msg = db.add_chat_message(
                session.id,
                "user",
                f"Câu hỏi số {turn}: Tại sao lim(x→0) sin(x)/x = 1 trong bài học này?",
                request_id=req_id,
                status="completed",
            )
            last_user_id = user_msg["id"]
            db.add_chat_message(
                session.id,
                "assistant",
                f"Trả lời số {turn}: Dùng định lý kẹp với cos(x) ≤ sin(x)/x ≤ 1 khi x → 0.",
                request_id=req_id,
                status="completed",
            )

        for _ in range(READ_WARMUP):
            db.list_chat_messages(session.id, limit=CHAT_LIMIT)
            db.get_chat_history_before(session.id, last_user_id, limit=CHAT_HISTORY_LIMIT)

        list_times: list[float] = []
        listed: list[dict[str, Any]] = []
        for _ in range(CHAT_RUNS):
            start = time.perf_counter()
            listed = db.list_chat_messages(session.id, limit=CHAT_LIMIT)
            list_times.append((time.perf_counter() - start) * 1000.0)

        hist_times: list[float] = []
        history: list[tuple[str, str]] = []
        for _ in range(CHAT_RUNS):
            start = time.perf_counter()
            history = db.get_chat_history_before(session.id, last_user_id, limit=CHAT_HISTORY_LIMIT)
            hist_times.append((time.perf_counter() - start) * 1000.0)

        query_plans = _explain_queries(db_path, session.id, last_user_id)

        return {
            "turns": CHAT_TURNS,
            "messages": CHAT_TURNS * 2,
            "list_limit": CHAT_LIMIT,
            "list_returned": len(listed),
            "list": _stats_ms(list_times),
            "history_limit": CHAT_HISTORY_LIMIT,
            "history_returned": len(history),
            "history": _stats_ms(hist_times),
            "query_plans": query_plans,
        }


def _explain_queries(db_path: Path, session_id: str, user_message_id: str) -> dict[str, list[str]]:
    queries = {
        "undo_last_select_tx": (
            "SELECT * FROM transactions WHERE session_id = ? AND undone = 0 ORDER BY rowid DESC LIMIT 1",
            (session_id,),
        ),
        "next_z": (
            "SELECT MAX(z_index) FROM elements WHERE page_id = ?",
            ("page_dummy",),
        ),
        "get_chat_history_before": (
            """
            SELECT u.content AS question, a.content AS answer
            FROM chat_messages AS u
            JOIN chat_messages AS a ON a.rowid = (
                SELECT rowid FROM chat_messages
                WHERE session_id = u.session_id AND request_id = u.request_id
                  AND role = 'assistant' AND status = 'completed'
                ORDER BY rowid DESC LIMIT 1
            )
            WHERE u.session_id = ? AND u.role = 'user' AND u.status <> 'cancelled'
              AND u.rowid < (SELECT rowid FROM chat_messages WHERE session_id = ? AND id = ?)
            ORDER BY u.rowid DESC LIMIT ?
            """,
            (session_id, session_id, user_message_id, CHAT_HISTORY_LIMIT),
        ),
    }
    plans: dict[str, list[str]] = {}
    conn = sqlite3.connect(str(db_path))
    try:
        for name, (sql, params) in queries.items():
            rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
            plans[name] = [str(r[3]) for r in rows]
    finally:
        conn.close()
    return plans


def print_report(board_results: list[dict[str, Any]], chat_result: dict[str, Any]) -> None:
    print("### 1. Whiteboard Operations by Board Size (median / P95 ms)\n")
    print(
        "| Elements | `add_element` (ms/op) | `batch_50` total (ms) | `batch_50` (ms/op) | "
        "`get_elements` (ms) | Payload (KB) | `undo_last` (ms) | `redo_last` (ms) | "
        "`find_free_spot` (ms) | Peak Mem `find_spot` (KB) | DB Size (KB) |"
    )
    print("|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in board_results:
        print(
            f"| {r['size']} "
            f"| {r['add']['median']:.2f} / {r['add']['p95']:.2f} "
            f"| {r['batch_total']['median']:.2f} / {r['batch_total']['p95']:.2f} "
            f"| {r['batch_per_op_median']:.2f} / {r['batch_per_op_p95']:.2f} "
            f"| {r['get_total']['median']:.2f} / {r['get_total']['p95']:.2f} "
            f"| {r['payload_kb']:.1f} "
            f"| {r['undo']['median']:.2f} / {r['undo']['p95']:.2f} "
            f"| {r['redo']['median']:.2f} / {r['redo']['p95']:.2f} "
            f"| {r['find_spot']['median']:.2f} / {r['find_spot']['p95']:.2f} "
            f"| {r['find_spot_peak_kb']:.1f} "
            f"| {r['db_size_kb']:.1f} |"
        )

    print("\n### 2. `get_elements` Breakdown (median / P95 ms)\n")
    print(
        "| Elements | DB Query (ms) | JSON Decode (ms) | Pydantic Build (ms) | Total (ms) | Peak Mem (KB) | Found Spot |"
    )
    print("|---:|---:|---:|---:|---:|---:|---|")
    for r in board_results:
        print(
            f"| {r['size']} "
            f"| {r['get_db_query']['median']:.2f} / {r['get_db_query']['p95']:.2f} "
            f"| {r['get_json_decode']['median']:.2f} / {r['get_json_decode']['p95']:.2f} "
            f"| {r['get_model_build']['median']:.2f} / {r['get_model_build']['p95']:.2f} "
            f"| {r['get_total']['median']:.2f} / {r['get_total']['p95']:.2f} "
            f"| {r['get_peak_kb']:.1f} "
            f"| `{r['found_spot']}` |"
        )

    print("\n### 3. Long Chat History (200 turns / 400 messages)\n")
    print("| Operation | Limit | Returned | Median / P95 (ms) |")
    print("|---|---:|---:|---:|")
    print(
        f"| `list_chat_messages` | {chat_result['list_limit']} | {chat_result['list_returned']} "
        f"| {chat_result['list']['median']:.2f} / {chat_result['list']['p95']:.2f} |"
    )
    print(
        f"| `get_chat_history_before` | {chat_result['history_limit']} | {chat_result['history_returned']} "
        f"| {chat_result['history']['median']:.2f} / {chat_result['history']['p95']:.2f} |"
    )

    print("\n### 4. SQLite Query Plans (Diagnostic)\n")
    for name, lines in chat_result["query_plans"].items():
        print(f"- **{name}**:")
        for line in lines:
            print(f"  - `{line}`")


def main() -> None:
    board_results = [benchmark_board_size(size) for size in BOARD_SIZES]
    chat_result = benchmark_chat_history()
    print_report(board_results, chat_result)


if __name__ == "__main__":
    main()
