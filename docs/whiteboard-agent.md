# Agent trong Whiteboard

## Luồng mặc định

1. Dùng `sessionId` và `pageId` của lượt chat. Ưu tiên công thức, chữ, vùng chọn, bước bài giảng và tham số mô phỏng đã có trong ngữ cảnh.
2. Câu hỏi giải thích thông thường trả lời ngay. Khi người học muốn ghi lên bảng, dùng `annotate_selection` hoặc thao tác tương ứng. Chỉ gọi `get_board_state`, `get_selection` hoặc xem ảnh nếu thiếu dữ liệu để làm tiếp.
3. Khi cần kiểm chứng phép tính, gọi `verify_math_python` một lần với biểu thức, giả thiết và giá trị cần kiểm tra. Kết quả ngắn giúp giữ ngữ cảnh cho bước tiếp theo.
4. Sau khi thao tác, cho biết người học nên nhìn vào đâu hoặc thử thay đổi gì. Khi `inlineBoard` được bật, phản hồi xuất hiện cạnh vùng chọn và trong lịch sử chat. Với MCP hoặc CLI xử lý một câu hỏi trong hàng đợi, cập nhật nó bằng `whiteboard_answer_question` hoặc thao tác tương đương.

Trong app, chọn một đối tượng hoặc dùng **Bút hỏi AI (Q)** để khoanh một vùng. Chọn **Giải thích**, **Gợi ý**, **Tìm lỗi** hoặc nhập câu hỏi ngay trên bảng. **Giải tiếp trên bảng** yêu cầu agent đặt bước giải cạnh vùng chọn. Lượt chat mang theo trang, ID phần tử và tọa độ vùng chọn tại thời điểm gửi. Agent chỉ gọi `inspect_board_visual` khi cần đọc hình, PDF hoặc nét viết tay.

| Tình huống | Agent trong app | MCP hoặc CLI |
| --- | --- | --- |
| Giải thích vùng khoanh | `annotate_selection` đặt ghi chú cạnh vùng nếu cần | `whiteboard_get_selection`, rồi `whiteboard_apply_batch` nếu cần ghi |
| Cập nhật bài giảng | `get_lecture_state` nếu chưa biết bước, rồi `add_lecture_step` hoặc `add_lecture_explanation` | Các tool `lecture_*` |
| Chèn mô phỏng | `add_simulation` với preset đã biết. Gọi `get_simulation_catalog` khi cần tra | `whiteboard_get_registry`, rồi `whiteboard_add_simulation` hoặc một batch |
| Đổi tham số mô phỏng hiện có | `set_simulation_params` với ID đối tượng và các giá trị cần đổi | Thêm nút `simulationActions` vào bước bài giảng để áp dụng trong app |
| Kiểm tra bài viết tay | `inspect_board_visual` đúng vùng cần xem | `whiteboard_get_screenshot` đúng vùng |

Dùng LaTeX thuần cho `add_formula`, còn văn bản Markdown dùng `$…$` hoặc `$$…$$`. Đặt lời giải cạnh nội dung học sinh. Gom các thao tác MCP cùng mục tiêu trong một batch để có thể hoàn tác cùng nhau.

## Tạo mô phỏng với ít bước

Bắt đầu từ điều người học cần quan sát. Chọn một ví dụ chạy được ngay, một tham số chính và một so sánh có ý nghĩa. Dùng `add_simulation` với cấu hình JSON thay cho việc sinh lại mã của cả mô phỏng.

- Matter.js cho cơ học 2D. Các preset thường dùng là `matter-physics-pendulum`, `matter-physics-projectile` và `matter-physics-collision`.
- Mafs cho hàm số, vector, dao động và sóng. `mafs-function-transform` biểu diễn y = a·f(x − h) + k và cho thấy đồ thị gốc bên cạnh đồ thị biến đổi.
- Dùng preset đo lường riêng nếu bài cần so sánh định lượng, chẳng hạn `projectile-motion`, `simple-pendulum`, `derivative-tangent` hoặc `riemann-sum`.
- Nếu cần một hiện tượng mới mà các preset không thể biểu diễn, agent có quyền sửa workspace dùng mẫu [SimSDK](../visualization-engine/templates/sim-template.html) và hướng dẫn [Visual Engine](../visualization-engine/README.md). Agent trong app có thể chèn hoặc chỉnh preset từ danh mục.

Ví dụ lệnh app để mở bài tập phản xạ và dịch parabol.

```json
{
  "simKey": "mafs-function-transform",
  "title": "Phản xạ và dịch parabol",
  "params": {"family": "quadratic", "a": -1, "h": 2, "k": 1}
}
```

Một nút trong `add_lecture_step.simulationActions` có thể dùng `{"label":"So sánh khi h = 0","target":"<elementId>","params":{"h":0}}`. Lấy `elementId` từ kết quả chèn. Nhắm theo ID nếu có nhiều bản sao. Với cùng mô phỏng, giữ các tham số khác ổn định để người học thấy tác động của một thay đổi.

Khi kiểm tra mô phỏng mới, mở trên bảng và trực tiếp trong trình duyệt, thử thay đổi điều khiển bằng chuột và bàn phím, kiểm tra đơn vị, trạng thái ban đầu, chế độ tối và kích thước iframe hẹp. Đồng bộ giá trị điều khiển qua `SimSDK.bindBridge`, `controls.sync()` và `emitState(snapshot())` khi người dùng thao tác. Gửi thông số hữu ích cho câu hỏi, tránh gửi từng điểm vẽ hay trạng thái mỗi khung hình.

## Chi phí và vòng lặp trong app

Tùy chọn **Chỉ nạp công cụ có liên quan** nằm trong Cài đặt AI khi dùng OpenAI-compatible. Agent nhận nhóm công cụ theo câu hỏi và có thể gọi `load_tools` để mở thêm. Tắt tùy chọn sẽ gửi toàn bộ danh sách công cụ nếu model thường chọn thiếu nhóm. Lịch sử gửi cho model ưu tiên các cặp hỏi–đáp hoàn tất gần nhất. Lịch sử hiển thị trong app vẫn lấy từ cơ sở dữ liệu. Khi model hỗ trợ ảnh, ảnh vùng bảng được tạo tạm và chỉ gửi ở vòng cần xem ảnh.

Lượt chạy có giới hạn vòng gọi model và giới hạn số lệnh thực thi. Lệnh đã thành công có thể được tham chiếu bằng kết quả trước đó. Lệnh đọc trạng thái được phép chạy lại sau khi bảng đổi. Kết quả chưa hoàn chỉnh do mất kết nối cần được kiểm tra trước khi chạy lại thao tác ghi. Với mọi thay đổi của agent, có thể xem ngay trên bảng rồi dùng **Hoàn tác của AI** nếu cần.
