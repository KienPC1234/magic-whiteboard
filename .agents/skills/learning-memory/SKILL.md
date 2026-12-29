---
name: learning-memory
description: >-
  Đọc và cập nhật hệ thống ghi nhớ quá trình học tập trong thư mục memory/
  (hồ sơ người học, tiến độ theo môn, lỗ hổng kiến thức, lỗi sai thường gặp,
  lịch ôn tập ngắt quãng). Kích hoạt khi bắt đầu phiên học mới, khi người học
  nói "tiếp tục", "xem tiến độ", hoặc sau khi hoàn thành một cột mốc học tập.
---

# Learning Memory

Duy trì tính liên tục lâu dài giữa các buổi học mà không làm phình to hoặc ghi rác vào hệ thống tệp.

## Cấu trúc bộ nhớ trong `memory/`

| Tệp | Vai trò | Khi nào đọc | Khi nào cập nhật |
| :--- | :--- | :--- | :--- |
| `memory/learner-profile.md` | Mục tiêu dài hạn, trình độ tổng quan, cách giải thích phù hợp | Đầu phiên mới / khi đổi môn | Khi người học chia sẻ mục tiêu mới hoặc phát hiện cách học hiệu quả |
| `memory/learning-progress.md` | Chủ đề đang học, bảng mức độ 0-5 theo từng kỹ năng | Đầu phiên / khi nói "tiếp tục" | Sau khi hoàn thành bài học, bài tập hoặc bài kiểm tra |
| `memory/knowledge-gaps.md` | Các kiến thức nền còn hổng cần bù đắp | Khi chọn bài giảng / tạo bài tập | Khi phát hiện hổng kiến thức hoặc khi đã bù đắp xong |
| `memory/mistakes.md` | Các lỗi tư duy, nhầm dấu, nhầm điều kiện hay gặp | Trước khi tạo đề ôn / bài tập | Khi người học mắc lỗi có tính hệ thống |
| `memory/review-schedule.md` | Lịch ôn tập ngắt quãng (Spaced Repetition) | Đầu phiên học / phiên ôn tập | Sau mỗi bài học mới hoặc mỗi lượt ôn tập |

## Quy trình đọc (Đầu phiên hoặc khi nói "Tiếp tục")

1. Đọc `memory/learning-progress.md` và `memory/review-schedule.md` (chỉ đọc các file còn lại khi cần thiết để tiết kiệm ngữ cảnh).
2. Tóm tắt ngắn 2 đến 3 dòng về chỗ đang dừng ở buổi trước và hỏi người học muốn tiếp tục hay chuyển sang chủ đề mới.

## Quy trình cập nhật (Cuối cột mốc học tập)

1. Chỉ lưu thông tin có giá trị sư phạm lâu dài (trạng thái kỹ năng, lỗ hổng, lỗi sai cụ thể, ngày ôn tiếp theo).
2. **Không** chép lại toàn bộ nội dung hội thoại và **không** lưu thông tin riêng tư không liên quan đến việc học.
3. **Không** tự ý nâng mức độ lên 4/5 hoặc 5/5 nếu chưa có bằng chứng rõ ràng từ câu trả lời hoặc bài làm độc lập của người học; luôn ghi rõ bằng chứng trong cột "Bằng chứng đánh giá".
4. Cập nhật ngày sửa đổi ở đầu tệp theo định dạng `YYYY-MM-DD`.

## Tài nguyên liên quan

- Thư mục bộ nhớ: `memory/`
- Quy trình phiên học: `.agents/workflows/study-session.md`
