# AI Classroom (Personal STEM Learning Workspace)

Ứng dụng lớp học AI cục bộ (Web / Desktop) tập trung vào **STEM định lượng (Toán học, Vật lý, Xác suất Thống kê)**, kết hợp bảng trắng tương tác, Lecture Script đồng bộ, kiểm chứng tính toán bằng Python Sandbox (SymPy/NumPy/SciPy/Pint), thư viện mô phỏng hợp nhất (React Native 60fps + HTML5) và vòng lặp luyện tập / ôn tập ngắt quãng (SRS).

## Tài liệu cho agent

[Hướng dẫn agent tương tác Whiteboard](docs/whiteboard-agent.md) mô tả cách đọc vùng chọn, ghi lên bảng, chọn hoặc điều khiển Matter.js và Mafs, và giảm số bước gọi model.

## Khởi chạy nhanh

```powershell
uv sync
uv run classroom                 # Khởi chạy server + mở trình duyệt (http://127.0.0.1:8765)
uv run classroom --desktop       # Khởi chạy ứng dụng desktop (pywebview)
uv run classroom doctor          # Kiểm tra môi trường, LLM config, registry và web build
uv run classroom stop            # Dừng server và agent
```

## Kiến trúc & Chức năng chính

| Thành phần | Đường dẫn | Vai trò |
| :--- | :--- | :--- |
| Backend API & WebSocket | `whiteboard/server.py`, `whiteboard/routers/` | FastAPI + SQLite WAL, quản lý phiên học, bảng trắng, bài giảng, luyện tập và ôn tập SRS |
| AI Agent Core | `whiteboard/openai_agent.py`, `whiteboard/agent_manager.py` | Streaming tool-calling OpenAI-compatible (DeepSeek/OpenAI/Ollama) kèm tùy chọn `agy` CLI và MCP (`whiteboard/mcp_server.py`) |
| Python Math Sandbox | `whiteboard/math_sandbox.py` | Chạy mã Python cô lập (whitelist `sympy`, `numpy`, `scipy`, `mpmath`, `pint`) để kiểm chứng công thức và tự động chấm bài tập |
| Unified Simulation Registry | `visualization-engine/core/registry.json`, `whiteboard/registry.py` | Một nguồn sự thật chung cho cả React Native Widgets (`matter-physics`, `mafs-wave`, động cơ nhiệt) và HTML5 Simulations (`derivative-tangent`, `riemann-sum`) |
| Frontend AI Classroom | `web/src/` | Whiteboard Canvas, Lecture Script, tab Luyện tập tự chấm, Dock Hỏi AI song song, Tìm kiếm PDF theo trang, Dashboard Tổng quan & Tổng kết buổi học |
| Bộ nhớ học tập | `data/whiteboard.db` -> `memory/*.md` | SQLite là nguồn sự thật chính (`learner_profile`, `topic_mastery`, `exercises`, `review_items`), tự động đồng bộ sang `memory/*.md` qua `whiteboard/learning_sync.py` |

## Kiểm thử & Phát triển

```powershell
# Kiểm thử backend & kiểm tra lint
uv run pytest -v
uv run ruff check whiteboard/ tools/ tests/

# Build lại frontend sau khi chỉnh sửa web/
cd web && npm run build
```
