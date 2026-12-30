---
name: lecture-script
description: >-
  Tạo và đồng bộ bài giảng Lecture Script bên phải AI Whiteboard theo từng
  Teaching Step (lời giảng tự nhiên, công thức, liên kết elementIds/highlightIds,
  nút điều khiển mô phỏng an toàn, giải thích mở rộng theo cấp độ và xuất
  PDF/HTML/Markdown). Kích hoạt khi người học muốn giảng bài có lời giảng đọc
  cùng bảng hoặc khi nhắn "giải thích đoạn tôi vừa chọn".
---

# Lecture Script

Duy trì 3 khu vực rõ ràng:
- **Antigravity CLI**: trò chuyện ngắn gọn, tóm tắt ý chính và trao đổi nhanh.
- **Whiteboard**: công thức, đồ thị, hình minh họa, mũi tên, highlight và mô phỏng.
- **Lecture Script**: lời giảng chi tiết, dễ đọc tiếng Việt, chia theo từng bước (`Teaching Step`).

## Phong cách lời giảng

- Viết như giáo viên đang nói trực tiếp với học sinh: tự nhiên, gần gũi, dẫn dắt trực giác trước khi đưa định nghĩa hình thức.
- `narration` hỗ trợ Markdown (`**đậm**`, `*nghiêng*`, danh sách, code block) và KaTeX inline `$...$` / display `$$...$$` trực tiếp trong sidebar.
- Không lặp lại khô khan công thức trên bảng; tập trung giải thích *tại sao*, *đến từ đâu*, *ý nghĩa thực tế*, *lỗi dễ nhầm*.
- Bổ sung lời giải thích mở rộng theo cấp độ (`intuition`, `basic`, `detailed`, `proof`, `application`, `advanced`) thay vì ghi đè nội dung cũ.
- Khi gắn `simulationActions`, đặt `target` khớp `simKey` trong `visualization-engine/core/registry.json` (hoặc `elementId`) để điều khiển đúng mô phỏng.
- Nút Replay trên từng bước giảng sẽ chạy tuần tự highlight các `elementIds` của bước đó; hãy điền đúng thứ tự xuất hiện sư phạm.

## Công cụ MCP / CLI

- MCP: `lecture_create`, `lecture_add_step`, `lecture_update_step`, `lecture_get_current_step`, `lecture_get_selection`, `lecture_get_reading_position`, `lecture_get_confusing_sections`, `lecture_link_elements`, `lecture_highlight`, `lecture_add_explanation`, `lecture_get_state`, `lecture_export`.
- CLI fallback:
  - `uv run python tools/board.py lecture state`
  - `uv run python tools/board.py lecture create --title "..." --subject "Toán học"`
  - `uv run python tools/board.py lecture add-step --lecture-id <id> --file step.json`
  - `uv run python tools/board.py lecture explain --lecture-id <id> --step-id step-02 --level intuition --content "..."`
  - `uv run python tools/board.py lecture export --lecture-id <id> --format pdf`
