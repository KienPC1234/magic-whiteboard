---
name: interactive-learning
description: >-
  Lựa chọn kiến trúc và xây dựng sản phẩm học tập tương tác tối ưu (HTML5 độc
  lập, Plotly, Marimo, Jupyter, Streamlit, Manim) với giao diện hiện đại, tối
  giản, hỗ trợ tiếng Việt và render công thức KaTeX. Kích hoạt khi cần tạo bài
  giảng HTML, mô phỏng, thí nghiệm ảo hoặc ứng dụng học tập tương tác.
---

# Interactive Learning

Đảm bảo mọi sản phẩm trực quan hóa hoặc bài giảng tương tác đều sử dụng được ngay, nhẹ, dễ thao tác và tối ưu cho việc học.

## Thứ tự ưu tiên công nghệ

Chọn công cụ đơn giản nhất giải quyết trọn vẹn bài toán:

1. **HTML tự chứa (Self-contained HTML)**: HTML5 Canvas / SVG + CSS tối giản + KaTeX (qua CDN kèm fallback). Mở trực tiếp bằng trình duyệt, không cần server. Dùng cho phần lớn mô phỏng Toán/Vật lý 2D và bài giảng có công thức phức tạp.
2. **Plotly Interactive HTML**: Xuất file `.html` tương tác cho đồ thị 3D, bề mặt giải tích nhiều biến, dữ liệu thống kê lớn (`uv sync --extra viz`).
3. **Marimo Notebook**: Khi bài học kết hợp văn bản, công thức, thanh trượt và code Python phản ứng tức thì (`uv sync --extra interactive`, chạy bằng `uv run marimo edit notebooks/<file>.py`).
4. **Jupyter Notebook**: Khi người học muốn thực hành từng cell khoa học dữ liệu / AI (`uv run jupyter lab`).
5. **Streamlit Application**: Khi cần dashboard đa trang chạy trên `localhost` (`uv run streamlit run simulations/<app>.py`).
6. **Manim Animation**: Khi cần video diễn hoạt chứng minh toán học từng khung hình (`uv sync --extra animation`).

*Nguyên tắc*: Không tạo server nếu một file HTML độc lập đã đủ. Nếu phải chạy server, dùng `localhost` và cung cấp đúng lệnh `uv run ...`.

## Chuẩn thiết kế giao diện (UI/UX cho học tập)

- **Tối giản và tập trung**: Nền sáng hoặc tối dịu mắt, tương phản cao, không trang trí thừa, không hiệu ứng gây xao nhãng.
- **Bố cục khoa học**: Vùng trực quan (Canvas/SVG) chiếm ưu thế bên trái hoặc trên; bảng điều khiển tham số và số liệu thời gian thực ở bên phải hoặc dưới; responsive trên màn hình nhỏ.
- **Màu sắc mang ý nghĩa nhất quán**:
  - Xanh dương (`#2563eb`): hàm chính, quỹ đạo, đường cong lý thuyết.
  - Cam/Đỏ (`#ea580c` / `#dc2626`): tiếp tuyến, vector gia tốc/lực, đường xấp xỉ.
  - Xanh lá (`#16a34a`): vector vận tốc, diện tích dương, kết quả chính xác.
  - Tím (`#7c3aed`): động năng, vector phụ, đường so sánh thứ hai.
- **Tiếng Việt chuẩn và công thức rõ ràng**: Mọi nhãn nút, thanh trượt, đơn vị và giải thích dùng tiếng Việt có dấu; công thức dùng KaTeX kèm fallback Unicode dễ đọc nếu không có mạng.
- **Kiểm tra chất lượng trước khi bàn giao**:
  - Không có placeholder, không nút bấm vô tác dụng.
  - Xử lý `devicePixelRatio` cho Canvas để nét chữ và đường vẽ sắc nét trên màn hình HiDPI.
  - Kiểm tra cú pháp JS bằng `node --check` trên script trích xuất.

## Tài nguyên liên quan

- Khung mẫu HTML: `templates/interactive-base.html`
- Bài giảng HTML mẫu: `lessons/calculus-fundamental-theorem.html`
