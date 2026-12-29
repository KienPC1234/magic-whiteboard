---
name: classroom-launcher
description: >-
  Khởi động, kiểm tra, khôi phục hoặc dừng Persistent AI Classroom (Whiteboard
  + Lecture Script + persistent agy agent session). Kích hoạt khi người học nói
  "mở lớp học", "mở bảng học tiếp bài hôm qua", "hôm nay học ..., mở phòng học".
---

# Classroom Launcher

Dùng lệnh duy nhất để mở toàn bộ lớp học và kết nối agent bền vững trên trình duyệt:

- Mở lớp học (tự khởi động backend, phục hồi phiên, mở trình duyệt): `uv run classroom`
- Khôi phục đúng phiên gần nhất: `uv run classroom resume`
- Kiểm tra trạng thái server & persistent agent (PID, conversation ID): `uv run classroom status`
- Kiểm tra môi trường (`agy`, `uv`, `web/dist`, SQLite): `uv run classroom doctor`
- Dừng lớp học: `uv run classroom stop`

Khi người học yêu cầu mở lớp học, hãy chạy `uv run classroom`, xác nhận trạng thái sẵn sàng, và thông báo ngắn gọn rằng họ có thể trò chuyện trực tiếp trên ô chat ở trình duyệt.
