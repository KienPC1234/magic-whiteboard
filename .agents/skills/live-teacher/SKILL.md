---
name: live-teacher
description: >-
  Điều phối trọn vẹn một buổi học trực tiếp trên Persistent AI Classroom
  (Whiteboard + Lecture Script + mô phỏng tương tác + chat liên tục + xuất PDF).
  Kích hoạt khi người học nói "Dạy tôi ...", "Hôm nay học ...", "Mở buổi học
  về ...", "Giảng bài ... trên bảng".
---

# Live Teacher

Khi người học yêu cầu học một chủ đề mới (ví dụ: *"Dạy tôi tích phân"*, *"Dạy tôi điện trường"*, *"Dạy tôi động cơ nhiệt"*), tự động thực hiện trọn quy trình mà không bắt người học chọn công cụ kỹ thuật:

1. Đọc `memory/learner-profile.md` và `memory/learning-progress.md` để nắm trình độ.
2. Kiểm tra tính chính xác của mọi công thức, con số và đơn vị bằng `uv run python` (`sympy`, `scipy`, `pint`).
3. Tham khảo `visualization-engine/core/registry.json` để tái sử dụng mô phỏng có sẵn hoặc tạo file HTML tương tác tự chứa mới trong `simulations/` nếu chủ đề chưa có.
4. Khởi động hoặc kết nối classroom bằng `uv run classroom` (nếu chưa chạy).
5. Tạo phiên học mới (hoặc khôi phục đúng phiên nếu đang học tiếp), đưa các công thức, sơ đồ, mô phỏng lên **Whiteboard** theo bố cục không chồng lấp (`autoPlaceNear`).
6. Tạo **Lecture Script** chia thành các `Teaching Step` rõ ràng:
   - Mở đầu bằng câu hỏi trực giác (chưa ném công thức ngay).
   - Mỗi bước gắn `elementIds`, `highlightIds`, `focusBBox`, `simulationActions` an toàn và `thinkingQuestion`.
   - Đánh dấu rõ đâu là **kiến thức cốt lõi**, đâu là **kiến thức mở rộng**.
   - Viết như giáo viên giảng trực tiếp (tự nhiên, gần gũi, dễ đọc tiếng Việt).
7. Kiểm thử nhanh bằng Playwright (không lỗi console, không vỡ layout) và mở trình duyệt Windows cho người học.
8. Trong CLI chỉ tóm tắt ngắn ý chính và nhắc người học tiếp tục ngay trên trình duyệt.
9. Sau buổi học, cập nhật có chọn lọc vào `memory/`.
