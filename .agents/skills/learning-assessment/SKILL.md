---
name: learning-assessment
description: >-
  Thiết kế bài kiểm tra chẩn đoán hoặc kiểm tra tổng kết, chấm bài chi tiết,
  phân tích nguyên nhân lỗi sai và cập nhật mức độ thành thạo vào memory/. Kích
  hoạt khi người học muốn kiểm tra kiến thức, làm bài test, nhờ chấm lời giải
  hoặc đánh giá trình độ hiện tại.
---

# Learning Assessment

Đánh giá chính xác mức độ hiểu bài thực sự của người học (phân biệt giữa nhớ vẹt, làm được theo mẫu và hiểu sâu bản chất), sau đó chuyển kết quả thành kế hoạch cải thiện cụ thể.

## Điều kiện kích hoạt

- Người học nói "kiểm tra mình phần này", "chấm giúp mình bài này", "đánh giá xem mình đang ở mức nào".
- Kết thúc một chương/chủ đề lớn cần kiểm tra trước khi đánh dấu đạt chuẩn (mức 4/5 trở lên).

## Quy trình thực hiện

1. **Xác định loại đánh giá**:
   - **Chẩn đoán đầu vào (Diagnostic)**: 3 đến 5 câu từ cơ bản đến nâng cao để xác định kiến thức nền và lỗ hổng tiên quyết.
   - **Kiểm tra quá trình (Formative)**: 1 đến 3 câu ngắn xen kẽ trong lúc học.
   - **Kiểm tra tổng kết (Summative)**: Bao phủ mọi kỹ năng con của chủ đề, có ít nhất 1 câu tổng hợp và 1 câu trường hợp biên.
2. **Tổ chức làm bài**:
   - Hỏi từng câu hoặc cụm ngắn (tối đa 3 câu) để tránh quá tải nhận thức.
   - Không gợi ý sớm trong chế độ kiểm tra trừ khi người học xin gợi ý (và ghi nhận rằng câu đó có dùng gợi ý).
3. **Chấm bài và phân loại lỗi sai**:
   - Kiểm chứng đáp số của người học bằng `uv run python` khi liên quan đến tính toán.
   - Phân loại rõ từng lỗi (nếu có):
     - **Lỗi khái niệm**: hiểu sai bản chất định nghĩa hoặc định lý.
     - **Lỗi điều kiện / giả thiết**: quên điều kiện xác định, quên đơn vị, dùng công thức ngoài phạm vi áp dụng.
     - **Lỗi biến đổi / tính toán**: sai dấu, sai đại số, sai làm tròn.
   - Chỉ rõ *sai ở dòng nào, tại sao sai* và đưa phản ví dụ trực quan nếu là lỗi khái niệm.
4. **Cập nhật hồ sơ học tập**:
   - Đánh giá lại thang 0-5 dựa trên bằng chứng thực tế.
   - Ghi nhận vào `memory/learning-progress.md`, `memory/knowledge-gaps.md`, `memory/mistakes.md` và lên lịch ôn trong `memory/review-schedule.md`.

## Quy tắc trung thực

- Không nâng điểm hoặc đánh dấu "thành thạo" khi người học trả lời mơ hồ hoặc phải dựa vào gợi ý mới làm được.
- Luôn kết thúc phần chấm bài bằng 1 đến 2 hành động tiếp theo cụ thể nhất (ôn lại đúng điểm yếu nào hoặc chuyển sang chủ đề nào).

## Tài nguyên liên quan

- Gia sư Socrates: `.agents/skills/socratic-tutor/SKILL.md`
- Ghi nhớ học tập: `.agents/skills/learning-memory/SKILL.md`
- Ôn tập ngắt quãng: `.agents/skills/knowledge-review/SKILL.md`
