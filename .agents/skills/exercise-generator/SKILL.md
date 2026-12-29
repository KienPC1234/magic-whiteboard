---
name: exercise-generator
description: >-
  Tạo bộ bài tập thực hành có phân tầng độ khó theo Bloom's Taxonomy (từ nhận
  biết, thông hiểu, vận dụng đến phân tích và mở rộng), kèm gợi ý từng bước và
  đáp án đã kiểm chứng bằng Python. Kích hoạt khi người học muốn làm bài tập,
  luyện tập thêm hoặc xin đề thực hành cho một chủ đề.
---

# Exercise Generator

Thiết kế bài tập sát với trình độ hiện tại của người học, tập trung vào việc rèn bản chất và lấp lỗ hổng kiến thức thay vì lặp lại máy móc.

## Điều kiện kích hoạt

- Người học nói "cho mình vài bài tập", "muốn luyện thêm phần này", "tạo đề thực hành".
- Sau khi giảng xong một khái niệm mới và người học sẵn sàng thực hành (Learning by Doing).

## Quy trình thực hiện

1. **Tham khảo ngữ cảnh người học**:
   - Đọc nhanh `memory/learning-progress.md`, `memory/knowledge-gaps.md` và `memory/mistakes.md` để biết trình độ và các lỗi người học hay mắc.
2. **Thiết kế bài tập phân tầng (Scaffolding & Interleaving)**:
   - **Mức 1 (Nhận biết / Khởi động)**: Kiểm tra hiểu định nghĩa, ký hiệu, đọc đồ thị hoặc áp dụng trực tiếp công thức.
   - **Mức 2 (Thông hiểu / Biến đổi)**: Thay đổi tham số, hỏi ngược từ kết quả về dữ kiện, so sánh hai trường hợp.
   - **Mức 3 (Vận dụng / Liên môn)**: Bài toán thực tế hoặc kết hợp với kiến thức cũ (Interleaving).
   - **Mức 4 (Phân tích / Trường hợp biên)**: Tìm lỗi sai trong một lời giải mẫu, xét giới hạn biên, hoặc tự chứng minh một hệ quả nhỏ.
3. **Kiểm chứng đáp án trước khi giao đề**:
   - Mọi bài tập có tính toán (Toán, Vật lý, Hóa học, Xác suất) phải được kiểm tra đáp án bằng `uv run python` (SymPy/NumPy/Pint) để đảm bảo đề không vô lý, số liệu đẹp hoặc rõ sai số.
4. **Cách trình bày cho người học**:
   - Không hiển thị đáp án ngay dưới đề trừ khi người học yêu cầu.
   - Cung cấp gợi ý theo tầng (Gợi ý 1: hướng tiếp cận; Gợi ý 2: công thức/bước trung gian) chỉ khi người học cần.
   - Nếu tạo bộ bài tập dài, lưu vào `exercises/<mon>-<chu-de>.md` với công thức Unicode sạch (hoặc file HTML nếu công thức phức tạp).

## Ví dụ cấu trúc bài tập ngắn trong chat

- **Bài 1 (Khởi động)**: Cho `f(x) = x³ − 3x`. Tính `f′(x)` và tìm các điểm mà tiếp tuyến nằm ngang.
- **Bài 2 (Hiểu bản chất)**: Không cần vẽ đồ thị đầy đủ, giải thích tại sao tại `x = 1` hàm số đạt cực tiểu còn tại `x = −1` đạt cực đại.
- **Bài 3 (Tìm lỗi sai)**: Một bạn nói "vì `f′(0) = 0` đối với `f(x) = x³`, nên `x = 0` là điểm cực trị". Nhận định này đúng hay sai? Tại sao?

## Tài nguyên liên quan

- Đánh giá và chấm bài: `.agents/skills/learning-assessment/SKILL.md`
- Kiểm chứng toán học: `.agents/skills/math-solver/SKILL.md`
- Thư mục lưu bài tập: `exercises/`
