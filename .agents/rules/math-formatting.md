---
description: Quy tắc trình bày công thức toán học trong terminal chat không hỗ trợ LaTeX.
---

# Quy tắc trình bày công thức toán học

Môi trường chat terminal không render được mã LaTeX thô. (Lưu ý: giao diện web AI Classroom `ChatSidebar` và `Lecture Script` có hỗ trợ KaTeX nên có thể dùng `$...$` và `$$...$$` khi trả lời trực tiếp trên web.)

1. Không viết mã LaTeX thô (`\frac`, `\int`, `\sum`, `\sqrt`, `\alpha`, `$$...$$`) trong câu trả lời chat thông thường.
2. Luôn dùng ký hiệu Unicode Toán học và Plain Text Math:
   - Số mũ & chỉ số: `x²`, `x³`, `xⁿ`, `v₀`, `x₁`, `x₂`, `aᵢ`
   - Phép toán & giải tích: `×`, `÷`, `±`, `≈`, `≠`, `≤`, `≥`, `→`, `∞`, `√`, `∂`, `∇`, `∫`, `∑`, `∏`, `Δ`, `π`, `θ`, `ω`, `λ`, `σ`, `μ`, `ε`
   - Phân số đơn giản: `a/b`, `½at²`, `sin(x)/x`
3. Với phân số phức tạp, hệ phương trình hoặc ma trận, đặt trong code block để giữ đúng cột:
   ```text
           x² + 2x + 1
   f(x) = ─────────────
              x − 1
   ```
   ```text
       ┌ 1  2  3 ┐
   A = │ 4  5  6 │
       └ 7  8  9 ┘
   ```
4. Nếu một biểu thức quá phức tạp để đọc bằng Unicode/ASCII, tạo tệp HTML render bằng KaTeX (hoặc ảnh PNG/SVG bằng Matplotlib), gửi đường dẫn tệp cho người học, đồng thời vẫn giải thích ý nghĩa bằng văn bản dễ hiểu ngay trong chat.
