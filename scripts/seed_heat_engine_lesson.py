"""Verify Heat Engine physics with Pint/SymPy and seed the complete 10-part live lesson."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import httpx
import pint

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from whiteboard.config import DEFAULT_BASE_URL

BASE_URL = DEFAULT_BASE_URL


def verify_physics() -> dict[str, float]:
    ureg = pint.UnitRegistry()
    Q1 = 1000.0 * ureg.joule
    Q2 = 600.0 * ureg.joule
    A = Q1 - Q2
    H = (A / Q1).to_base_units().magnitude
    assert math.isclose(A.magnitude, 400.0)
    assert math.isclose(H, 0.40)

    T1 = 600.0 * ureg.kelvin
    T2 = 300.0 * ureg.kelvin
    H_max = (1.0 - (T2 / T1)).magnitude
    assert math.isclose(H_max, 0.50)
    assert H <= H_max

    print(f"[PASS] Physics verified (Pint): A = {A}, H = {H*100:.1f}%, Carnot Hmax = {H_max*100:.1f}%")
    return {"Q1": 1000.0, "Q2": 600.0, "A": 400.0, "H": 40.0, "T1": 600.0, "T2": 300.0, "Hmax": 50.0}


def seed_lesson() -> tuple[str, str, str]:
    with httpx.Client(base_url=BASE_URL, timeout=30.0) as client:
        # Check if already seeded
        sessions = client.get("/api/sessions").json()
        existing = next((s for s in sessions if "Động cơ nhiệt" in s["title"]), None)
        if existing:
            lec_res = client.get("/api/lectures/active", params={"session_id": existing["id"]}).json()
            if lec_res.get("lecture"):
                print(f"[INFO] Existing Heat Engine session found: {existing['id']}")
                return existing["id"], existing["activePageId"], lec_res["lecture"]["id"]

        # Create fresh Heat Engine classroom session
        r = client.post("/api/sessions", json={"title": "Động cơ nhiệt — Vật lý 12", "subject": "Vật lý"})
        r.raise_for_status()
        sess_id = r.json()["session"]["id"]
        p1 = r.json()["pages"][0]["id"]
        client.patch(f"/api/pages/{p1}", json={"title": "Trực giác & Năng lượng", "background": "grid"})

        p2 = client.post(f"/api/sessions/{sess_id}/pages", json={"title": "Piston & Động cơ 4 kỳ", "background": "dotted", "activate": False}).json()["id"]
        p3 = client.post(f"/api/sessions/{sess_id}/pages", json={"title": "Carnot & Bài tập", "background": "grid", "activate": False}).json()["id"]

        # ---------------- Page 1 Elements ----------------
        batch_p1 = {
            "sessionId": sess_id,
            "pageId": p1,
            "author": "agent",
            "label": "heat_engine_page1",
            "actions": [
                {
                    "op": "add",
                    "element": {
                        "id": "he_title",
                        "type": "text",
                        "x": 70,
                        "y": 32,
                        "width": 560,
                        "height": 42,
                        "content": "ĐỘNG CƠ NHIỆT — VẬT LÝ LỚP 12",
                        "style": {"strokeColor": "#1d4ed8", "fontSize": 22},
                    },
                },
                {
                    "op": "add",
                    "element": {
                        "id": "he_chain",
                        "type": "sticky",
                        "x": 70,
                        "y": 86,
                        "width": 700,
                        "height": 88,
                        "content": "Năng lượng hóa học (nhiên liệu)  →  Nhiệt năng (khí nóng)  →  Cơ năng (piston, trục khuỷu)  →  Chuyển động",
                        "style": {"strokeColor": "#d97706", "fillColor": "#fef3c7", "fontSize": 14, "rounded": True},
                    },
                },
                {
                    "op": "add",
                    "element": {
                        "id": "he_f_work",
                        "type": "formula",
                        "x": 70,
                        "y": 170,
                        "width": 230,
                        "height": 58,
                        "content": "A = Q_1 - Q_2",
                        "mathSource": "A = Q_1 - Q_2",
                        "style": {"strokeColor": "#16a34a", "fontSize": 22},
                    },
                },
                {
                    "op": "add",
                    "element": {
                        "id": "he_f_eff",
                        "type": "formula",
                        "x": 320,
                        "y": 168,
                        "width": 310,
                        "height": 66,
                        "content": "H = \\frac{A}{Q_1} = \\frac{Q_1 - Q_2}{Q_1}",
                        "mathSource": "H = \\frac{A}{Q_1} = \\frac{Q_1 - Q_2}{Q_1}",
                        "style": {"strokeColor": "#7c3aed", "fontSize": 20},
                    },
                },
                {
                    "op": "add",
                    "element": {
                        "id": "he_sim_flow",
                        "type": "simulation",
                        "x": 70,
                        "y": 250,
                        "width": 840,
                        "height": 520,
                        "content": "/simulations/heat-engine-flow.html",
                        "meta": {"title": "Mô phỏng Dòng năng lượng & Giới hạn Carnot", "simKey": "heat-engine-flow"},
                    },
                },
            ],
        }
        client.post("/api/batch", json=batch_p1).raise_for_status()

        # ---------------- Page 2 Elements ----------------
        batch_p2 = {
            "sessionId": sess_id,
            "pageId": p2,
            "author": "agent",
            "label": "heat_engine_page2",
            "actions": [
                {
                    "op": "add",
                    "element": {
                        "id": "he_sim_piston",
                        "type": "simulation",
                        "x": 60,
                        "y": 48,
                        "width": 820,
                        "height": 430,
                        "content": "/simulations/heat-engine-piston.html",
                        "meta": {"title": "Xi lanh, Piston & Phân tử khí (Định tính)", "simKey": "heat-engine-piston"},
                    },
                },
                {
                    "op": "add",
                    "element": {
                        "id": "he_sim_4stroke",
                        "type": "simulation",
                        "x": 60,
                        "y": 500,
                        "width": 880,
                        "height": 500,
                        "content": "/simulations/four-stroke-engine.html",
                        "meta": {"title": "Động cơ xăng 4 kỳ & Đồ thị p–V", "simKey": "four-stroke-engine"},
                    },
                },
            ],
        }
        client.post("/api/batch", json=batch_p2).raise_for_status()

        # ---------------- Page 3 Elements ----------------
        batch_p3 = {
            "sessionId": sess_id,
            "pageId": p3,
            "author": "agent",
            "label": "heat_engine_page3",
            "actions": [
                {
                    "op": "add",
                    "element": {
                        "id": "he_f_carnot",
                        "type": "formula",
                        "x": 70,
                        "y": 60,
                        "width": 360,
                        "height": 72,
                        "content": "H_{\\max} = 1 - \\frac{T_2}{T_1} \\quad (T_1, T_2 \\text{ tính bằng K})",
                        "mathSource": "H_{\\max} = 1 - \\frac{T_2}{T_1}",
                        "style": {"strokeColor": "#d97706", "fontSize": 22},
                    },
                },
                {
                    "op": "add",
                    "element": {
                        "id": "he_ex_box",
                        "type": "sticky",
                        "x": 70,
                        "y": 160,
                        "width": 660,
                        "height": 230,
                        "content": (
                            "BÀI TẬP VẬN DỤNG (tự làm trước khi hỏi gợi ý):\n"
                            "1. [Nhận biết] Trong một chu trình, động cơ nhiệt nhận Q₁ = 1000 J và thải Q₂ = 600 J. Hỏi công A và hiệu suất H?\n"
                            "2. [Thông hiểu] Vì sao xe máy vẫn phải có két nước/cánh tản nhiệt dù không muốn mất nhiệt?\n"
                            "3. [Vận dụng] Một động cơ nhiệt có hiệu suất 30% sinh công 1500 J mỗi chu trình. Tính Q₁ và Q₂.\n"
                            "4. [Mở rộng - Carnot] Động cơ làm việc giữa 327 °C và 27 °C. Có thể đạt hiệu suất 55% không?"
                        ),
                        "style": {"strokeColor": "#2563eb", "fillColor": "#eff6ff", "fontSize": 14, "rounded": True},
                    },
                },
            ],
        }
        client.post("/api/batch", json=batch_p3).raise_for_status()

        # ---------------- Synchronized 10-Step Lecture Script ----------------
        lec = client.post(
            "/api/lectures",
            json={
                "sessionId": sess_id,
                "pageId": p1,
                "title": "Động cơ nhiệt — Vật lý lớp 12",
                "subject": "Vật lý",
                "summary": "Bài học 10 phần kết hợp trực giác, sơ đồ dòng năng lượng, piston phân tử, động cơ xăng 4 kỳ, đồ thị p–V, giới hạn Carnot và bài tập.",
            },
        ).json()["lecture"]
        lid = lec["id"]

        steps = [
            {
                "stepId": "step-01",
                "title": "Khởi động: Tại sao đốt nhiên liệu lại làm bánh xe quay?",
                "narration": (
                    "Hãy nghĩ về chiếc xe máy hay ô tô bạn đi mỗi ngày. Bạn đổ xăng vào bình, bật khóa đề và bánh xe quay được. "
                    "Chưa cần vội nhìn công thức — hãy hình dung dòng năng lượng đang chảy qua chiếc xe:\n\n"
                    "Năng lượng hóa học trong xăng → Nhiệt năng (khí rất nóng) → Cơ năng (piston bị đẩy đi, trục quay) → Chuyển động.\n\n"
                    "Và có một câu hỏi thú vị: vì sao mọi động cơ xe máy dù xịn đến đâu vẫn bắt buộc phải có cánh tản nhiệt hoặc két nước làm mát?"
                ),
                "elementIds": ["he_title", "he_chain"],
                "highlightIds": ["he_chain"],
                "focusBBox": {"x": 50, "y": 20, "width": 720, "height": 180},
                "thinkingQuestion": "Nếu muốn xe tiết kiệm xăng tối đa, liệu ta có thể loại bỏ hoàn toàn hệ thống làm mát để giữ lại 100% nhiệt lượng không?",
            },
            {
                "stepId": "step-02",
                "title": "Bản chất của động cơ nhiệt (3 bộ phận cốt lõi)",
                "narration": (
                    "Động cơ nhiệt là thiết bị chuyển hóa một phần nhiệt năng thành công cơ học thông qua một chất trung gian gọi là chất công tác (ví dụ: hơi nước hoặc hỗn hợp khí cháy).\n\n"
                    "Để hoạt động liên tục theo từng chu trình lặp đi lặp lại, mọi động cơ nhiệt đều cần 3 thành phần:\n"
                    "• Nguồn nóng: cung cấp nhiệt lượng Q₁ cho chất công tác.\n"
                    "• Chất công tác (trong xi lanh/piston): giãn nở sinh công có ích A.\n"
                    "• Nguồn lạnh: nhận phần nhiệt lượng thải ra Q₂ để chất công tác quay về trạng thái ban đầu."
                ),
                "elementIds": ["he_sim_flow"],
                "highlightIds": ["he_sim_flow"],
                "focusBBox": {"x": 60, "y": 235, "width": 860, "height": 540},
            },
            {
                "stepId": "step-03",
                "title": "Mô phỏng dòng năng lượng & Hiệu suất H",
                "narration": (
                    "Nhìn vào sơ đồ dòng năng lượng (Sankey) bên cạnh. Ở đây Q₁ và Q₂ là độ lớn của nhiệt lượng nhận vào và thải ra trong một chu trình.\n\n"
                    "Theo định luật bảo toàn năng lượng: phần nhiệt lượng còn lại sau khi trừ đi nhiệt thải Q₂ chính là công có ích A.\n"
                    "Hãy thử kéo thanh trượt trong mô phỏng: ví dụ Q₁ = 1000 J và Q₂ = 600 J → A = 400 J, tức hiệu suất H = 40%."
                ),
                "formulas": ["A = Q_1 - Q_2", "H = \\frac{A}{Q_1} = \\frac{Q_1 - Q_2}{Q_1}"],
                "elementIds": ["he_f_work", "he_f_eff", "he_sim_flow"],
                "highlightIds": ["he_f_work", "he_f_eff"],
                "simulationActions": [
                    {"label": "Ví dụ chuẩn (40%)", "target": "heat-engine-flow", "params": {"Q1": 1000, "Q2": 600, "T1": 600, "T2": 300}},
                    {"label": "Động cơ xăng (~25%)", "target": "heat-engine-flow", "params": {"Q1": 1200, "Q2": 900, "T1": 600, "T2": 300}},
                ],
                "thinkingQuestion": "Nếu giữ nguyên Q₁ = 1000 J và giảm Q₂ từ 600 J xuống 500 J thì A và H thay đổi thế nào?",
            },
            {
                "stepId": "step-04",
                "title": "Góc nhìn vi mô: Piston và phân tử khí",
                "narration": (
                    "Chuyển sang trang 'Piston & Động cơ 4 kỳ' trên thanh trang phía trên để thử mô phỏng xi lanh – piston.\n\n"
                    "Khi ta cấp nhiệt (+Q), các phân tử khí chuyển động nhanh hơn và va chạm mạnh hơn vào mặt dưới piston. Tổng lực đẩy F = p·S thắng lực cản bên ngoài, đẩy piston đi lên và thực hiện công cơ học.\n\n"
                    "Lưu ý: mô phỏng này là mô hình minh họa định tính giúp bạn nối hình ảnh vi mô (phân tử) với vĩ mô (giãn nở sinh công)."
                ),
                "elementIds": ["he_sim_piston"],
                "highlightIds": ["he_sim_piston"],
                "simulationActions": [
                    {"label": "Cấp nhiệt (+Q)", "target": "heat-engine-piston", "params": {"mode": "heat"}},
                    {"label": "Làm lạnh (−Q)", "target": "heat-engine-piston", "params": {"mode": "cool"}},
                ],
            },
            {
                "stepId": "step-05",
                "title": "Động cơ đốt trong 4 kỳ (Động cơ xăng)",
                "narration": (
                    "Một động cơ xăng thực tế hoàn thành 1 chu trình sau 4 kỳ (2 vòng quay trục khuỷu, tức 720°):\n"
                    "1. Kỳ nạp (0°–180°): van nạp mở, hút hỗn hợp xăng–không khí.\n"
                    "2. Kỳ nén (180°–360°): hai van đóng, piston đi lên nén khí.\n"
                    "3. Kỳ cháy & giãn nở (360°–540°): bugi đánh lửa, khí cháy đẩy piston xuống sinh công!\n"
                    "4. Kỳ thải (540°–720°): van thải mở, đẩy khí thải ra ngoài.\n\n"
                    "Động cơ diesel không có bugi: không khí được nén tới áp suất rất cao tự nóng rồi mới phun nhiên liệu để tự bốc cháy."
                ),
                "elementIds": ["he_sim_4stroke"],
                "highlightIds": ["he_sim_4stroke"],
                "simulationActions": [
                    {"label": "Xem Kỳ 1: Nạp", "target": "four-stroke-engine", "params": {"stroke": 0}},
                    {"label": "Xem Kỳ 3: Sinh công", "target": "four-stroke-engine", "params": {"stroke": 2}},
                ],
            },
            {
                "stepId": "step-06",
                "title": "Đồ thị p–V và ý nghĩa diện tích",
                "narration": (
                    "Bên phải mô phỏng động cơ 4 kỳ là đồ thị p–V lý tưởng. Điểm màu đỏ chạy cùng đúng vị trí góc quay trục khuỷu của piston.\n\n"
                    "Trong một chu trình kín, diện tích bên trong vòng lặp biểu diễn độ lớn công cơ học mà chất khí thực hiện sau mỗi chu trình. Vòng lặp thực tế luôn có góc bo tròn và tổn thất so với đường lý tưởng."
                ),
                "elementIds": ["he_sim_4stroke"],
                "highlightIds": ["he_sim_4stroke"],
            },
            {
                "stepId": "step-07",
                "title": "Vì sao hiệu suất KHÔNG BAO GIỜ đạt 100%?",
                "narration": (
                    "Đây là lỗi hiểu nhầm rất phổ biến! Nhiều bạn nghĩ hiệu suất thấp hơn 100% chỉ do ma sát.\n\n"
                    "Thực ra có 2 nguyên nhân khác nhau:\n"
                    "• Giới hạn bản chất (Nguyên lý II nhiệt động lực học): ngay cả khi động cơ hoàn hảo không có ma sát, vẫn bắt buộc phải thải một phần nhiệt lượng Q₂ ra nguồn lạnh mới khép kín được chu trình.\n"
                    "• Tổn thất kỹ thuật: ma sát cơ khí, truyền nhiệt qua thành xi lanh, đốt cháy chưa hết nhiên liệu làm hiệu suất thực tế còn thấp hơn nữa."
                ),
                "explanations": [
                    {
                        "level": "intuition",
                        "title": "Hình ảnh dễ nhớ",
                        "content": "Giống như cối xay nước: nước từ cao chảy xuống thấp mới làm bánh xe quay được. Không thể biến toàn bộ nước ở hồ trên thành chuyển động mà không để nước thoát xuống hạ lưu.",
                        "author": "agent",
                    }
                ],
            },
            {
                "stepId": "step-08",
                "title": "[Kiến thức mở rộng] Giới hạn hiệu suất Carnot",
                "narration": (
                    "Phần này là kiến thức mở rộng vượt nhẹ khỏi phần cốt lõi để bạn hiểu rõ trần giới hạn vật lý:\n\n"
                    "Một động cơ lý tưởng hoạt động thuận nghịch giữa nguồn nóng có nhiệt độ tuyệt đối T₁ (Kelvin) và nguồn lạnh T₂ (Kelvin) có hiệu suất lớn nhất có thể là Hmax = 1 − T₂/T₁.\n\n"
                    "Luôn đổi từ độ C sang Kelvin (T = t + 273) trước khi thay số! Mọi động cơ thực tế đều có H < Hmax."
                ),
                "formulas": ["H_{\\max} = 1 - \\frac{T_2}{T_1} \\quad (T = t + 273\\text{ K})"],
                "elementIds": ["he_f_carnot", "he_sim_flow"],
                "highlightIds": ["he_f_carnot"],
                "simulationActions": [
                    {"label": "Thử vượt Carnot (kiểm chứng)", "target": "heat-engine-flow", "params": {"Q1": 1000, "Q2": 450, "T1": 800, "T2": 300}},
                ],
            },
            {
                "stepId": "step-09",
                "title": "Bài tập tương tác phân tầng",
                "narration": (
                    "Mở trang 'Carnot & Bài tập' trên bảng (hoặc đọc ở đây) và thử tự làm từng câu:\n"
                    "1. [Nhận biết] Q₁ = 1000 J, Q₂ = 600 J → tính A và H.\n"
                    "2. [Thông hiểu] Vì sao xe máy phải có bộ phận làm mát?\n"
                    "3. [Vận dụng] H = 30%, A = 1500 J → tính Q₁ và Q₂.\n"
                    "4. [Mở rộng] Nguồn nóng 327 °C, nguồn lạnh 27 °C. Có thể đạt H = 55% không?\n\n"
                    "Bạn có thể nhắn đáp án ngay vào ô chat bên dưới để mình chấm và gợi ý nếu cần!"
                ),
                "elementIds": ["he_ex_box"],
                "highlightIds": ["he_ex_box"],
            },
            {
                "stepId": "step-10",
                "title": "Tổng kết & Cheat Sheet ôn tập",
                "narration": (
                    "Tóm tắt nhanh:\n"
                    "• Động cơ nhiệt: chuyển hóa một phần nhiệt năng thành công cơ học theo chu trình.\n"
                    "• A = Q₁ − Q₂ (đơn vị: J).\n"
                    "• H = A / Q₁ = (Q₁ − Q₂) / Q₁ (thường viết theo %).\n"
                    "• Lỗi hay gặp: (1) nghĩ H < 100% chỉ do ma sát; (2) quên đổi °C sang K khi dùng công thức Carnot.\n\n"
                    "Bạn có thể bấm biểu tượng cài đặt ở đầu sidebar Bài giảng để xuất toàn bộ bài học thành PDF, HTML hoặc Markdown!"
                ),
                "formulas": ["A = Q_1 - Q_2", "H = \\frac{A}{Q_1}", "H_{\\max} = 1 - \\frac{T_2}{T_1}"],
            },
        ]

        for st in steps:
            client.post(f"/api/lectures/{lid}/steps", json=st).raise_for_status()

        client.patch(f"/api/lectures/{lid}/state", json={"currentStepId": "step-01", "readingMode": "all"}).raise_for_status()
        # Activate page 1 and mark session most recent
        client.patch(f"/api/sessions/{sess_id}", json={"activePageId": p1})
        print(f"[PASS] Seeded complete 10-part Heat Engine lesson: session={sess_id}, lecture={lid}")
        return sess_id, p1, lid


def main() -> int:
    verify_physics()
    seed_lesson()
    return 0


if __name__ == "__main__":
    sys.exit(main())
