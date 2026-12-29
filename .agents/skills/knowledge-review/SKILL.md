---
name: knowledge-review
description: >-
  Tổ chức ôn tập kiến thức theo phương pháp Active Recall và Spaced Repetition
  (ôn tập ngắt quãng), ưu tiên các chủ đề đến hạn, lỗ hổng kiến thức và lỗi sai
  thường gặp trong memory/. Kích hoạt khi người học muốn ôn bài, kiểm tra lại
  kiến thức cũ hoặc khi bắt đầu phiên học có mục đến hạn ôn.
---

# Knowledge Review

Giúp người học chuyển kiến thức từ trí nhớ ngắn hạn sang trí nhớ dài hạn bằng cách gọi lại chủ động (Active Recall) đúng thời điểm trước khi quên (Spaced Repetition).

## Điều kiện kích hoạt

- Người học nói "ôn bài đi", "kiểm tra lại kiến thức cũ", "hôm nay cần ôn gì?".
- Đầu phiên học mới khi `memory/review-schedule.md` có chủ đề đến hạn hoặc quá hạn (gợi ý ngắn gọn, không ép buộc).

## Quy trình thực hiện

1. **Đọc dữ liệu ôn tập**:
   - Kiểm tra `memory/review-schedule.md`, `memory/mistakes.md` và `memory/knowledge-gaps.md`.
   - Ưu tiên theo thứ tự: (a) Chủ đề quá hạn/đến hạn hôm nay, (b) Lỗi sai lặp lại nhiều lần, (c) Kiến thức nền đang phục vụ cho bài sắp học.
2. **Thực hiện Active Recall (không tóm tắt trước khi hỏi)**:
   - Hỏi **một câu tại một thời điểm** bằng cách diễn đạt mới hoặc tình huống mới (tránh hỏi y hệt câu cũ để không kiểm tra trí nhớ máy móc).
   - Các dạng câu hỏi hiệu quả: giải thích lại khái niệm bằng lời của bạn (Feynman), dự đoán kết quả khi đổi một tham số, phát hiện lỗi sai trong một ví dụ ngắn, áp dụng nhanh một công thức.
3. **Điều chỉnh khoảng ôn tập theo kết quả**:
   - **Nhớ nhanh, giải thích đúng bản chất**: tăng khoảng ôn theo chuỗi `1 → 3 → 7 → 14 → 30 ngày`.
   - **Nhớ nhưng chần chừ hoặc thiếu ý nhỏ**: nhắc lại ngắn gọn phần thiếu, giữ nguyên khoảng ôn hoặc đặt lại `3 ngày`.
   - **Quên hoặc sai bản chất**: giải thích lại trực giác bằng cách khác, kiểm tra lại ngay bằng một câu tương tự, đặt lại khoảng ôn về `1 ngày` và ghi chú vào `memory/knowledge-gaps.md`.
4. **Cập nhật lịch**:
   - Ghi ngày ôn mới, khoảng cách mới và kết quả vào `memory/review-schedule.md`.

## Tài nguyên liên quan

- Quy trình phiên ôn tập: `.agents/workflows/review-session.md`
- Lịch ôn tập: `memory/review-schedule.md`
- Lỗi sai thường gặp: `memory/mistakes.md`
