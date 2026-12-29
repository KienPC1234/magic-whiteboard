---
name: math-visualizer
description: >-
  Thiết kế và tạo đồ thị, hình minh họa và mô phỏng tương tác Toán học (Đại số,
  Giải tích, Đại số tuyến tính, Giải tích nhiều biến, Xác suất thống kê) bằng
  HTML5 Canvas/SVG + KaTeX độc lập hoặc Matplotlib/Plotly. Kích hoạt khi người
  học muốn xem đồ thị, hình dung trực giác toán học hoặc khi hình ảnh giúp hiểu
  nhanh hơn lời giải thích.
---

# Math Visualizer

Biến các khái niệm toán học trừu tượng thành mô hình trực quan tương tác mà người học có thể kéo tham số, phóng to, quan sát sự thay đổi theo thời gian thực và đối chiếu trực tiếp với công thức.

## Điều kiện kích hoạt

- Người học nói "vẽ đồ thị", "mô phỏng thử xem", "cho mình nhìn trực quan", "hình dung như thế nào?".
- Chủ đề thuộc nhóm cần trực giác hình học mạnh:
  - **Đại số**: đồ thị hàm số, nghiệm, giao điểm, phép tịnh tiến/co giãn đồ thị, hệ phương trình.
  - **Giải tích**: giới hạn, cát tuyến tiến đến tiếp tuyến, đạo hàm cấp cao, cực trị, tổng Riemann, tích phân có dấu, thể tích tròn xoay, chuỗi Taylor, chuỗi Fourier.
  - **Đại số tuyến tính**: vector, phép chiếu, tích vô hướng/có hướng, biến đổi tuyến tính của lưới tọa độ, trị riêng và vector riêng.
  - **Giải tích nhiều biến**: mặt 3D, đạo hàm riêng, vector gradient, Gradient Descent, trường vector, phương trình vi phân.
  - **Xác suất thống kê**: phân phối chuẩn/nhị thức/Poisson, mô phỏng Monte Carlo, Luật số lớn, Định lý giới hạn trung tâm, hồi quy tuyến tính.

## Quy trình thực hiện

1. **Chọn công cụ phù hợp nhất**:
   - Ưu tiên 1: File **HTML tự chứa (self-contained)** lưu trong `simulations/` hoặc `visualizations/`, dùng HTML5 Canvas / SVG + KaTeX CDN (có fallback chữ đẹp nếu offline). Người học mở thẳng bằng trình duyệt, không cần chạy server.
   - Ưu tiên 2: **Matplotlib** (`uv run python ...`) xuất ảnh PNG/SVG sắc nét vào `visualizations/` khi chỉ cần hình tĩnh chất lượng cao hoặc đồ thị khoa học phức tạp.
   - Ưu tiên 3: **Plotly** (cần `uv sync --extra viz`) cho đồ thị 3D tương tác nhanh.
   - Ưu tiên 4: **Manim** (cần `uv sync --extra animation`) khi người học yêu cầu video hoạt họa giải thích dài.
2. **Tiêu chuẩn thiết kế mô phỏng Toán học**:
   - Thanh trượt điều chỉnh tham số có hiển thị giá trị số trực tiếp.
   - Nút điều khiển Play / Pause / Reset khi có chuyển động (ví dụ: `h → 0`, số hình chữ nhật `n` tăng dần, bước lặp Gradient Descent).
   - Hỗ trợ Zoom và Pan trên canvas đồ thị khi phù hợp.
   - Danh sách hàm mẫu hoặc kịch bản chọn nhanh (presets) để người học thử ngay.
   - Hiển thị công thức render đẹp (KaTeX) và giá trị tính toán theo thời gian thực (so sánh giá trị xấp xỉ với giá trị chính xác nếu có).
   - Chú thích trực quan (legend, nhãn trục, đường gióng) và khung giải thích ngắn gọn bằng tiếng Việt ngay trên trang.
   - Giao diện tối giản, dễ đọc, tương thích nhiều kích thước màn hình.
3. **Kiểm chứng toán học và kỹ thuật**:
   - Kiểm tra công thức tính toán trong JS/Python bằng `sympy`/`numpy` qua `uv run` để chắc chắn không sai dấu, sai miền xác định hay sai tích phân.
   - Kiểm tra cú pháp JavaScript bằng `node --check` (tách khối script kiểm tra nhanh) để đảm bảo không lỗi runtime cơ bản.
4. **Trình bày cho người học**:
   - Cung cấp đường dẫn file có thể mở trực tiếp.
   - Tóm tắt 2 đến 3 điểm cần chú ý khi kéo thanh trượt (ví dụ: "Hãy kéo h về sát 0 và quan sát đường cát tuyến màu cam khớp dần vào tiếp tuyến màu xanh").

## Tài nguyên liên quan

- Mẫu giao diện chung: `templates/interactive-base.html`
- Mô phỏng mẫu tham khảo: `simulations/derivative-tangent.html`, `simulations/riemann-sum.html`
- Xây dựng giao diện tương tác: `.agents/skills/interactive-learning/SKILL.md`
