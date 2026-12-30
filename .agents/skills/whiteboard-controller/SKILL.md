---
name: whiteboard-controller
description: >-
  Điều khiển bảng học tập tương tác AI Whiteboard qua MCP hoặc CLI bridge
  (`tools/board.py`): đọc trạng thái bảng, vùng chọn, câu hỏi đang chờ, danh mục
  mô phỏng, thêm/sửa/xóa phần tử, undo thao tác của AI và xuất PDF. Kích hoạt khi
  người học nói "xem bảng", "tôi khoanh rồi", "viết lên bảng", "sửa bài tôi trên
  bảng", "đọc câu hỏi trên bảng".
---

# Whiteboard Controller

Kết nối hai chiều với bảng học tập chạy tại `http://127.0.0.1:8765`. Xem [hướng dẫn agent](../../../docs/whiteboard-agent.md) để chọn luồng app, MCP hoặc CLI và dùng ngữ cảnh đã có.

## Đọc trạng thái bảng & danh mục mô phỏng

Ưu tiên gọi MCP tool `whiteboard_*` nếu đã kết nối. Nếu chưa có MCP, dùng CLI fallback qua `uv run`:

- Đọc toàn bộ trạng thái trang hiện tại: `whiteboard_get_state` (`uv run python tools/board.py inspect`)
- Đọc vùng học sinh vừa khoanh/chọn (kèm gợi ý `freeSpotRight`): `whiteboard_get_selection` (`uv run python tools/board.py selection`)
- Đọc câu hỏi đang chờ trong hàng đợi Ask AI: `whiteboard_get_pending_questions` (`uv run python tools/board.py questions --status pending`)
- Đọc danh mục mô phỏng & `templateUrl`: `whiteboard_get_registry` (nguồn: `visualization-engine/core/registry.json`)
- Đọc thay đổi gần nhất: `whiteboard_get_recent_changes` (`uv run python tools/board.py changes --limit 30`)
- Chụp ảnh màn hình bảng hoặc một vùng (`region_json`): `whiteboard_get_screenshot` (`uv run python tools/board.py screenshot`)
- Quản lý server: `uv run python tools/board.py start --open` / `status` / `stop`

## Ghi, sửa, xóa trên bảng (Transaction an toàn)

- **Batch transaction**: dùng `whiteboard_apply_batch` (hoặc `uv run python tools/board.py apply --file outputs/actions.json`) để gom các thao tác liên quan thành một nhóm undo duy nhất.
- **Tạo văn bản / công thức**: `whiteboard_add_text` và `whiteboard_add_formula` hỗ trợ `width`, `height` và `auto_place_near_bbox_json` (lấy từ `selectionBox`). Backend tự ước lượng chiều cao theo word-wrap bên trong `max_width=560` để tránh đè chữ.
- **Sửa / xóa nhanh không cần tự ghép batch JSON**:
  - `whiteboard_update_element(element_id, patch_json)`
  - `whiteboard_delete_element(element_id)`
  - `whiteboard_clear_page(session_id, page_id)` (bỏ qua phần tử đang khóa `locked: true`)
- **Đóng câu hỏi từ hàng đợi**: khi làm qua MCP hoặc CLI độc lập và có `questionId`, gọi `whiteboard_answer_question(question_id, response)` (hoặc op `answer_question` trong batch) sau khi giải xong để badge `Waiting for Agent` không bị treo.
- **Đọc trạng thái mô phỏng đang mở**: ngữ cảnh chat gửi từ UI có thể kèm `activeSimStates` (thông số thực tế người học đang kéo trên các widget hoặc iframe mô phỏng). Dùng trực tiếp dữ liệu đó để giải thích đúng trạng thái trên màn hình.
- **Quy ước màu sắc**:
  - Đen/Trắng (`#0f172a` / `#f8fafc`): nội dung chính.
  - Xanh dương (`#2563eb`): giải thích của giáo viên.
  - Xanh lá (`#16a34a`): kết quả đúng.
  - Đỏ (`#dc2626`): lỗi cần chú ý.
  - Cam (`#ea580c`): highlight vùng đang phân tích.
  - Tím (`#7c3aed`): công thức quan trọng.
- Không tự ý xóa bài làm của người học. Ưu tiên highlight, vẽ mũi tên và viết nhận xét bên cạnh.
- Hoàn tác nhóm thao tác AI gần nhất: `whiteboard_undo_agent_action` (`uv run python tools/board.py undo-agent`).
- Xuất PDF: `whiteboard_export_pdf` (`uv run python tools/board.py export --pdf`).
