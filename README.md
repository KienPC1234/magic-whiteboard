# Personal AI Learning Workspace

Môi trường học tập cá nhân lâu dài hỗ trợ đa môn học (Toán học, Vật lý, Hóa học, Sinh học, Khoa học máy tính, Lập trình, AI, Xác suất thống kê, Tiếng Anh), kết hợp giảng dạy trực tiếp, kiểm chứng tính toán bằng Python (`uv`) và mô phỏng tương tác HTML5/KaTeX.

## Cấu trúc thư mục

| Thư mục / Tệp | Mục đích |
| :--- | :--- |
| `AGENTS.md` | Hướng dẫn vận hành và phong cách giáo viên cá nhân cho AI agent |
| `.agents/rules/` | Các quy tắc bổ sung (định dạng toán học terminal, quản lý môi trường `uv`) |
| `.agents/skills/` | 17 Agent Skills chuyên biệt cho giảng dạy, giải toán, mô phỏng, đánh giá, Whiteboard, Lecture Script và Classroom |
| `.agents/workflows/` | Quy trình chuẩn cho phiên học mới và phiên ôn tập |
| `whiteboard/` | Backend FastAPI + WebSocket, SQLite WAL, Persistent `agy` Agent Manager, MCP server và CLI launchers |
| `web/` | Frontend React + TypeScript + Vite + Tailwind + KaTeX cho AI Whiteboard, Lecture Script và Floating Chat |
| `visualization-engine/` | Registry (`core/registry.json`) các mô phỏng tương tác và bài giảng có thể điều khiển qua JSON |
| `memory/` | Hồ sơ người học, tiến độ, lỗ hổng kiến thức, lỗi sai thường gặp, lịch ôn tập |
| `subjects/` | Tài liệu và ghi chú phân theo từng môn học |
| `lessons/` | Bài giảng HTML/Markdown có công thức render đẹp |
| `exercises/` | Bài tập thực hành và lời giải đã kiểm chứng |
| `simulations/` | Mô phỏng tương tác Toán học và Vật lý (HTML độc lập hoặc Python) |
| `visualizations/` | Đồ thị, biểu đồ, hình minh họa xuất từ Python/HTML |
| `notebooks/` | Jupyter / Marimo notebooks tương tác |
| `animations/` | Script và video Manim khi cần hoạt họa chuyên sâu |
| `templates/` | Mẫu HTML/CSS/KaTeX dùng chung cho bài giảng và mô phỏng |
| `tools/` | Công cụ runtime (`board.py`, `verify_demos.py`) kiểm chứng toán học, vật lý và điều khiển bảng |
| `tests/` | Kiểm thử E2E cho Whiteboard, Lecture Script và Classroom |
| `scripts/` | Script khởi tạo dữ liệu mẫu và QA một lần |
| `resources/` | Tài liệu tham khảo ngoài |
| `outputs/` | Kết quả xuất tạm thời |

## Môi trường Python (`uv`)

Workspace dùng `uv` để quản lý môi trường `.venv` và dependencies trong `pyproject.toml` / `uv.lock`.

- Đồng bộ môi trường cơ bản (`sympy`, `numpy`, `scipy`, `mpmath`, `pandas`, `matplotlib`, `pint`):
  ```powershell
  uv sync
  ```
- Chạy script Python không cần kích hoạt `.venv` thủ công:
  ```powershell
  uv run python tools/verify_demos.py
  ```
- Cài thêm nhóm thư viện tùy chọn chỉ khi cần:
  ```powershell
  uv sync --extra viz          # plotly, seaborn, altair, ipywidgets
  uv sync --extra interactive  # jupyterlab, notebook, marimo, streamlit
  uv sync --extra physics      # pygame, pymunk, vpython
  uv sync --extra animation    # manim
  ```

## Mô phỏng và bài giảng mẫu

Mở trực tiếp các tệp HTML sau bằng trình duyệt:

1. `simulations/derivative-tangent.html` - Mô phỏng đạo hàm và cát tuyến tiến đến tiếp tuyến
2. `simulations/riemann-sum.html` - Mô phỏng tích phân bằng tổng Riemann
3. `simulations/projectile-motion.html` - Mô phỏng chuyển động ném xiên có vector và đồ thị
4. `simulations/simple-pendulum.html` - Mô phỏng con lắc đơn (so sánh mô hình chính xác và góc nhỏ)
5. `lessons/calculus-fundamental-theorem.html` - Bài giảng Định lý Cơ bản của Giải tích (render KaTeX)
