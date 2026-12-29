---
name: math-solver
description: >-
  Giải bài tập Toán học từng bước rõ ràng, trình bày bằng ký hiệu Unicode dễ đọc
  trong terminal và kiểm chứng kết quả bằng SymPy, NumPy, SciPy hoặc mpmath qua
  uv run. Kích hoạt khi người học nhờ giải bài tập toán, kiểm tra lời giải, tính
  đạo hàm, tích phân, giới hạn, hệ phương trình, ma trận hoặc xác suất.
---

# Math Solver

Giải bài toán theo hướng giúp người học hiểu phương pháp tư duy, đồng thời đảm bảo độ chính xác tuyệt đối bằng kiểm chứng mã Python qua `uv run`.

## Điều kiện kích hoạt

- Người học gửi đề bài toán yêu cầu giải hoặc kiểm tra đáp án.
- Người học hỏi "chứng minh công thức này", "tính tích phân này", "giải hệ phương trình này".
- Cần xác minh bất kỳ phép biến đổi đại số, giải tích, đại số tuyến tính hoặc xác suất nào không tầm thường.

## Quy trình thực hiện

1. **Phân tích đề bài và điều kiện**:
   - Xác định rõ dữ kiện, ẩn số, miền xác định và giả thiết.
   - Nếu người học đang muốn tự làm (chế độ HINT/TUTOR), chỉ đưa gợi ý bước đầu thay vì giải trọn gói.
2. **Kiểm chứng bằng code trước khi chốt đáp án**:
   - Chạy Python qua `uv run python -c "..."` (dùng `sympy` cho kết quả ký hiệu chính xác, `numpy`/`scipy` cho kiểm tra số, `mpmath` cho độ chính xác cao).
   - Khi phù hợp, kiểm tra chéo bằng phương pháp độc lập (ví dụ: lấy đạo hàm của nguyên hàm để kiểm tra tích phân, thế nghiệm ngược lại phương trình gốc, kiểm tra bằng giá trị số tại vài điểm).
3. **Trình bày lời giải sư phạm**:
   - Trình bày bằng Unicode Mathematical Symbols và Plain Text Math (theo `.agents/rules/math-formatting.md`), không in LaTeX thô.
   - Giải thích *tại sao* chọn bước biến đổi đó (ý tưởng chiến lược) trước khi thực hiện phép tính.
   - Phân biệt rõ: **Kết quả chính xác** (dạng phân số, căn thức, π, e) và **Kết quả gần đúng** (số thập phân).
4. **Kiểm tra lại và mở rộng**:
   - Nêu ngắn cách tự kiểm tra nhanh (ví dụ: xét trường hợp biên, đơn vị, dấu).
   - Nếu bài toán có ý nghĩa hình học đẹp, đề xuất minh họa bằng `math-visualizer`.

## Ví dụ kiểm chứng bằng uv

```powershell
uv run python -c "import sympy as sp; x = sp.Symbol('x'); f = x**2 * sp.sin(x); I = sp.integrate(f, (x, 0, sp.pi)); print('Exact:', I, 'Numeric:', I.evalf(8))"
```

## Tài nguyên liên quan

- Quy tắc hiển thị toán học: `.agents/rules/math-formatting.md`
- Tính toán khoa học nâng cao: `.agents/skills/scientific-computing/SKILL.md`
- Trực quan hóa đồ thị: `.agents/skills/math-visualizer/SKILL.md`
