---
name: whiteboard-controller
description: >-
  Điều khiển bảng học tập tương tác AI Whiteboard qua MCP hoặc CLI bridge
  (`tools/board.py`): đọc trạng thái bảng, vùng chọn, câu hỏi đang chờ, thêm
  văn bản/công thức/mũi tên/highlight/mô phỏng, undo thao tác của AI và xuất PDF.
  Kích hoạt khi người học nói "xem bảng", "tôi khoanh rồi", "viết lên bảng",
  "sửa bài tôi trên bảng", "đọc câu hỏi trên bảng".
---

# Whiteboard Controller

Kết nối hai chiều với bảng học tập chạy tại `http://127.0.0.1:8765`.

## Kiểm tra và đọc bảng

Ưu tiên gọi MCP tool `whiteboard_*` nếu đã kết nối. Nếu chưa có MCP, dùng CLI fallback qua `uv run`:

- Khởi động bảng: `uv run python tools/board.py start --open` (hoặc `uv run whiteboard`)
- Kiểm tra trạng thái: `uv run python tools/board.py status`
- Đọc toàn bộ trạng thái trang hiện tại: `uv run python tools/board.py inspect`
- Đọc vùng học sinh vừa khoanh/chọn (kèm gợi ý `freeSpotRight`): `uv run python tools/board.py selection`
- Đọc câu hỏi đang chờ trong hàng đợi Ask AI: `uv run python tools/board.py questions --status pending`
- Đọc thay đổi gần nhất: `uv run python tools/board.py changes --limit 30`
- Chụp ảnh màn hình bảng: `uv run python tools/board.py screenshot`

## Ghi lên bảng (Transaction an toàn)

- Gom các thao tác liên quan thành **một batch** để người học có thể Undo cả nhóm thao tác AI mà không ảnh hưởng nét viết của họ:
  `uv run python tools/board.py apply --file outputs/actions.json`
- Luôn dùng `author: "agent"` và `autoPlaceNear` (lấy từ `selectionBox`) để hệ thống tự tìm khoảng trống, tránh viết đè lên bài làm của người học.
- Quy ước màu sắc:
  - Đen/Trắng (`#0f172a` / `#f8fafc`): nội dung chính.
  - Xanh dương (`#2563eb`): giải thích của giáo viên.
  - Xanh lá (`#16a34a`): kết quả đúng.
  - Đỏ (`#dc2626`): lỗi cần chú ý.
  - Cam (`#ea580c`): highlight vùng đang phân tích.
  - Tím (`#7c3aed`): công thức quan trọng.
- Không tự ý xóa bài làm của người học. Luôn ưu tiên highlight, vẽ mũi tên và viết nhận xét bên cạnh.
- Hoàn tác nhóm thao tác AI gần nhất: `uv run python tools/board.py undo-agent`.
- Xuất PDF: `uv run python tools/board.py export --pdf`.
