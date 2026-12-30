---
name: interactive-learning
description: >-
  Lựa chọn kiến trúc và xây dựng sản phẩm học tập tương tác tối ưu (HTML5 độc
  lập dùng SimSDK, Plotly, Marimo, Jupyter, Streamlit, Manim) với giao diện hiện
  đại, hỗ trợ tiếng Việt, dark mode và render công thức KaTeX. Kích hoạt khi cần
  tạo bài giảng HTML, mô phỏng, thí nghiệm ảo hoặc ứng dụng học tập tương tác.
---

# Interactive Learning

Đảm bảo mọi sản phẩm trực quan hóa hoặc bài giảng tương tác đều dùng được ngay, nhẹ, dễ thao tác và đồng bộ tốt với AI Whiteboard.

## Tái sử dụng trước khi sinh mã

Chọn preset theo mục tiêu cần quan sát. Dùng Matter.js cho chuyển động 2D, Mafs cho đồ thị hàm số, sóng và vector. Với bài dịch, co giãn hoặc đối xứng đồ thị, dùng `mafs-function-transform` với `family`, `a`, `h`, `k`. Xem [luồng tạo và điều khiển mô phỏng](../../../docs/whiteboard-agent.md#tạo-mô-phỏng-với-ít-bước). Dùng mẫu SimSDK khi cần hiện tượng mới.

## Thứ tự ưu tiên công nghệ

1. **HTML tương tác dùng `SimSDK` (ưu tiên cho mô phỏng nhúng Whiteboard)**: sao chép `visualization-engine/templates/sim-template.html`, dùng `/engine/core/sim-sdk.js` (`v1.2.0`) và `/engine/core/sim-theme.css`. Tự động hỗ trợ DPR, `ResizeObserver`, dark mode, control schema và đồng bộ `postMessage` 2 chiều.
2. **HTML tự chứa độc lập (Standalone HTML)**: khi cần file mở thẳng bằng `file://` không qua server (`/engine` không khả dụng), nhúng trực tiếp CSS/JS tối giản + KaTeX CDN kèm fallback.
3. **Plotly Interactive HTML**: đồ thị 3D, bề mặt giải tích nhiều biến, dữ liệu lớn (`uv sync --extra viz`).
4. **Marimo Notebook**: bài học kết hợp văn bản, thanh trượt và Python phản ứng tức thì (`uv sync --extra interactive`, chạy bằng `uv run marimo edit notebooks/<file>.py`).
5. **Jupyter Notebook**: thực hành từng cell khoa học dữ liệu / AI (`uv run jupyter lab`).
6. **Streamlit Application**: dashboard đa trang localhost (`uv run streamlit run simulations/<app>.py`).
7. **Manim Animation**: video diễn hoạt chứng minh toán học từng khung hình (`uv sync --extra animation`).

## Hợp đồng khi tạo mô phỏng nhúng Whiteboard

- Đăng ký vào `visualization-engine/core/registry.json` kèm `id`, `category`, `title`, `url`, `parameters`, `supportsPostMessage: true`.
- Dùng `SimSDK.bindBridge(SIM_ID, onAction, getState)` và gọi `bridge.emitState(snapshot())` khi người học kéo thanh trượt hoặc nhấn nút, để AI nhận được `activeSimStates` trong chat.
- Dùng `SimSDK.createControls(...)` và gọi `controls.sync()` khi nhận `wb_sim_action` từ Lecture Script hoặc AI.
- Đọc theme từ `document.documentElement.getAttribute("data-theme") === "dark"` khi vẽ Canvas để màu chữ/lưới/đường cong luôn đủ tương phản ở cả chế độ sáng và tối.

## Chuẩn thiết kế giao diện

- **Tối giản và tập trung**: Canvas/SVG chiếm ưu thế; điều khiển và KPI ở cột phải; responsive khi nhúng trong iframe hẹp (`<= 780px`).
- **Màu sắc mang ý nghĩa nhất quán**:
  - Xanh dương (`#2563eb` / `#60a5fa` dark): hàm chính, quỹ đạo, đường cong lý thuyết.
  - Cam/Đỏ (`#ea580c` / `#dc2626`): tiếp tuyến, vector lực/gia tốc, đường xấp xỉ.
  - Xanh lá (`#16a34a`): vector vận tốc, diện tích dương, kết quả đúng.
  - Tím (`#7c3aed`): động năng, đại lượng phụ, đường so sánh.
- **Kiểm tra chất lượng trước khi bàn giao**:
  - Không placeholder, không nút bấm vô tác dụng.
  - Xử lý `devicePixelRatio` qua `SimSDK.setupCanvas`.
  - Kiểm tra cú pháp JS bằng `node --check` trên script.

## Tài nguyên liên quan

- Runtime & tài liệu chi tiết: `visualization-engine/README.md`
- Template chuẩn cho mô phỏng nhúng Whiteboard: `visualization-engine/templates/sim-template.html`
- Danh mục mô phỏng: `visualization-engine/core/registry.json`
- Khung HTML độc lập không server: `templates/interactive-base.html`
- Bài giảng HTML mẫu: `lessons/calculus-fundamental-theorem.html`
