"""Real persistent `agy` 2-turn conversation bridge acceptance test."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from whiteboard.agent_manager import AgentSessionManager
from whiteboard.db import WhiteboardDB


async def main() -> int:
    db = WhiteboardDB()
    sess = db.create_session("Real Agy Bridge Test", "Toán học")

    async def broadcast(ev: dict) -> None:
        et = ev.get("type")
        if et == "classroom_status":
            a = ev["agent"]
            print(f"  [STATUS] {a['status']}: {a['statusMessage']} (pid={a['pid']}, cid={a['conversationId']})")
        elif et == "chat_done":
            content = (ev["message"]["content"] or "").replace("\n", " ")
            print(f"  [DONE] {ev['status']}: {content[:180]}")

    mgr = AgentSessionManager(db, broadcast)
    agent = mgr.get(sess.id)

    try:
        # Turn 1
        print("--- TURN 1 ---")
        await agent.enqueue_message(
            "Trả lời ngắn đúng 1 câu, không cần gọi tool: Hôm nay tôi muốn học đạo hàm của x³.",
            request_id="real-t1",
        )
        for _ in range(180):
            if agent.active_request is None and not agent.queue:
                break
            await asyncio.sleep(0.25)
        pid1, cid1 = agent.pid, agent.conversation_id
        print(f"AFTER TURN 1 -> PID={pid1} CID={cid1}")

        # Turn 2 in the SAME process and SAME conversation
        print("--- TURN 2 ---")
        await agent.enqueue_message(
            "Trả lời ngắn đúng 1 câu, không cần gọi tool: Thế đạo hàm cấp hai của nó là gì?",
            request_id="real-t2",
        )
        for _ in range(180):
            if agent.active_request is None and not agent.queue:
                break
            await asyncio.sleep(0.25)
        pid2, cid2 = agent.pid, agent.conversation_id
        print(f"AFTER TURN 2 -> PID={pid2} CID={cid2}")

        assert pid1 is not None and pid1 == pid2, f"PID changed! {pid1} != {pid2}"
        assert cid1 is not None and cid1 == cid2, f"CID changed! {cid1} != {cid2}"
        msgs = db.list_chat_messages(sess.id)
        last_reply = msgs[-1]["content"] if msgs else ""
        assert "6x" in last_reply.lower(), f"Expected '6x' in Turn 2 reply, got: {last_reply}"
        print("[PASS] Real persistent agy 2-turn conversation verified (same PID, same CID, context retained)!")
        return 0
    finally:
        await mgr.stop_all()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
