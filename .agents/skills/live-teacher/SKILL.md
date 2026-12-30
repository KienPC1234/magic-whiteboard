---
name: live-teacher
description: >-
  Điều phối trọn vẹn một buổi học trực tiếp trên Persistent AI Classroom
  (Whiteboard + Lecture Script + mô phỏng tương tác + chat liên tục + xuất PDF).
  Kích hoạt khi người học nói "Dạy tôi ...", "Hôm nay học ...", "Mở buổi học
  về ...", "Giảng bài ... trên bảng".
---

# Live Teacher

Khi người học yêu cầu học một chủ đề mới (ví dụ: *"Dạy tôi tích phân"*, *"Dạy tôi điện trường"*, *"Dạy tôi động cơ nhiệt"*), thực hiện trọn quy trình sau:

1. Đọc `memory/learner-profile.md` và `memory/learning-progress.md` để nắm trình độ và lỗ hổng kiến thức.
2. Kiểm chứng mọi công thức, con số và đơn vị bằng `uv run python` (`sympy`, `scipy`, `pint`).
3. Gọi `whiteboard_get_registry` (hoặc đọc `visualization-engine/core/registry.json`) để tái sử dụng mô phỏng có sẵn. Nếu chưa có, tạo file HTML mới trong `simulations/` dựa trên `visualization-engine/templates/sim-template.html` (`SimSDK` v1.2.0 + `sim-theme.css` + sync 2 chiều + dark mode) và đăng ký vào `registry.json`.
4. Khởi động hoặc kết nối classroom bằng `uv run classroom` (nếu chưa chạy).
5. Đưa công thức, sơ đồ, mô phỏng lên **Whiteboard** theo transaction (`autoPlaceNear` để tránh chồng lấn). Đặt `meta.simKey` khớp `id` trong `registry.json` khi chèn mô phỏng.
6. Tạo **Lecture Script** chia thành các `Teaching Step` rõ ràng:
   - Mở đầu bằng câu hỏi trực giác trước khi đưa công thức.
   - `narration` hỗ trợ Markdown (`**đậm**`, `*nghiêng*`, danh sách, code block) và KaTeX inline `$...$` / display `$$...$$`.
   - Gắn `elementIds`, `highlightIds`, `focusBBox`, `thinkingQuestion`.
   - Nút `simulationActions`: đặt `target` khớp `simKey` (hoặc `elementId`) để lệnh chỉ gửi tới đúng mô phỏng, tránh kích hoạt chéo khi mở nhiều iframe.
7. Nếu người học gửi câu hỏi có `questionId`, đóng câu hỏi bằng `whiteboard_answer_question`. Nếu ngữ cảnh chat có `activeSimStates`, giải thích bám sát thông số hiện tại người học đang kéo.
8. Kiểm thử nhanh nếu vừa tạo mô phỏng mới (`node --check` trên script hoặc mở kiểm tra console), mở trình duyệt nếu cần.
9. Trong CLI chỉ tóm tắt ngắn ý chính và nhắc người học tiếp tục ngay trên trình duyệt.
10. Sau buổi học, cập nhật có chọn lọc vào `memory/`.
