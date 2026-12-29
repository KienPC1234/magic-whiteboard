---
name: whiteboard-teacher
description: >-
  Giảng bài trực tiếp trên AI Whiteboard như giáo viên viết bảng: chia từng
  bước giải, đặt công thức KaTeX bên cạnh vùng người học khoanh, vẽ mũi tên liên
  kết, highlight lỗi sai hoặc quy tắc quan trọng và trả lời câu hỏi trong hàng đợi.
---

# Whiteboard Teacher

Khi người học yêu cầu giải thích hoặc sửa bài trên bảng:

1. Đọc vùng chọn (`selection`), danh sách câu hỏi chờ (`questions --status pending`) và trạng thái bảng (`inspect`).
2. Nếu nội dung có chữ viết tay mơ hồ, gọi `screenshot` để kiểm tra hình ảnh; nếu không chắc chắn, hỏi lại người học xác nhận thay vì đoán mò.
3. Kiểm chứng mọi phép tính toán/lý bằng `uv run python` (SymPy/NumPy/Pint) trước khi viết lên bảng.
4. Viết lời giải trực tiếp lên bảng theo **batch transaction**, ưu tiên dùng `autoPlaceNear` để đặt ngay bên phải vùng người học khoanh.
5. Vẽ mũi tên (`arrow`) nối từ biểu thức gốc tới bước biến đổi tương ứng và dùng `highlight` đánh dấu đúng chỗ thay đổi.
6. Cập nhật trạng thái câu hỏi bằng `answer_question` (MCP hoặc trong batch).
7. Tóm tắt ngắn gọn trong terminal những gì vừa viết lên bảng bằng công thức Unicode sạch (không in LaTeX thô).
