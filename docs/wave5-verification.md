# MagicBoard Wave 5

Wave 5 được triển khai trên `master` tại `b2dba3c307a1e653f8faf463c7307f3535551c7d`. GitHub và checkout cục bộ cùng trỏ đến mốc này trước khi sửa. Các lượt kiểm tra dùng SQLite và cấu hình AI riêng cho kiểm thử.

## Luồng học chính

1. Nhập câu hỏi ngay trên bảng trống hoặc bấm dấu cộng để mở bảng khác. Có thể đặt tên, chọn môn và cấp độ, hoặc đính kèm ảnh và PDF trong cùng hộp thoại.
2. Hỏi “Dạy mình về phương trình bậc hai” để bắt đầu một chủ đề, hoặc “Số nguyên tố là gì?” để nhận một câu trả lời ngắn. Phạm vi do backend quyết định từ câu hỏi và ngữ cảnh.
3. Nhấp công thức hoặc chọn một vùng. Bấm **Xem giải thích** để đến bước liên quan, **Quay lại** để trở về vùng nhìn trước đó, hoặc nhập trực tiếp “Tại sao chỗ này lại đổi dấu?”.
4. Hỏi tiếp trong cùng vùng. Với một bước liên quan rõ ràng, có thể lưu phản hồi vào bước đó. **Ghi lên bảng** yêu cầu AI tạo một chú thích bên cạnh vùng chọn.
5. Hỏi “Cho mình một bài tương tự”, làm bài trên giấy rồi điền đáp án. Có thể mở từng gợi ý, yêu cầu lời giải hoặc thêm một dòng cách làm trước khi nộp.

## Thay đổi

- Câu hỏi gốc đi thẳng từ giao diện sang backend. Bộ định tuyến nhận các ý định rõ ràng bằng quy tắc tiếng Việt, giữ quyền quyết định cho mô hình khi câu hỏi còn mơ hồ. Bài giảng dùng các bước có mục đích và mở rộng theo yêu cầu. Số bài tập tùy câu hỏi.
- Hệ thống dùng lại LectureStep, ExplanationBlock, TeachingController, các thao tác bảng có giao dịch, hồ sơ luyện tập, SQLite và cơ chế chờ người học. Các tùy chọn nâng cao vẫn nằm trong menu bảng và các tab hiện có.
- Liên kết ưu tiên ID phần tử. Công thức cũ có thể tra theo nội dung chuẩn hóa khớp chính xác. Trường hợp có nhiều bước liên quan hiển thị danh sách chọn. SQLite tra vị trí phần tử theo ID khi bước giảng trỏ sang trang khác.
- Bảng giữ công thức, hình và đồ thị. Phần bài giảng giữ phần giải thích gắn với bước. Chat giữ hội thoại. Trong khi phản hồi đang hiện cạnh vùng chọn, chat ẩn cặp tin nhắn đó để tránh hiển thị hai lần.
- Bài tập chấp nhận các định dạng như `2; 3`, `{2, 3}`, `x = 2 hoặc x = 3`, và `2 và 3` khi đáp án chuẩn là tập nghiệm. Dấu phẩy được đọc theo dạng đáp án. Giá trị có thể hiểu theo hai cách được yêu cầu nhập rõ hơn.
- Xác nhận kết xuất đối chiếu phiên, trang, phiên bản, sự kiện và tab yêu cầu. Đồ thị báo sau khi có SVG. Mô phỏng báo sau khi khởi tạo và áp dụng tham số. Chú thích tự động cạnh PDF dùng vùng trống ngoài trang.

## Đối chiếu trải nghiệm

| Điều kiểm tra | Bằng chứng |
| --- | --- |
| Bắt đầu ngay, ít thiết lập | Hộp thoại một câu hỏi và nút tạo bảng trống. Trình duyệt xác nhận bảng trống mở mà không gọi nhà cung cấp. |
| Bố cục dễ đọc | Ảnh công thức, đồ thị và PDF có chú thích. Diện tích bảng lúc mở giữ ở 1355 × 766 px trên cửa sổ 1440 × 900 và 376 × 666 px trên 390 × 844. |
| Nhấp để hiểu, hỏi tại sao | Đối tượng liên kết tới bước sau trong hai công thức gần giống nhau. Câu hỏi kèm ID, biểu thức và bước trước. Thao tác quay lại khôi phục camera. |
| Độ dài và cách dạy | Có kiểm thử chỉ dẫn ưu tiên câu trả lời ngắn, thay đổi cách giảng và gợi ý từng phần. Chất lượng văn bản của mô hình thật cần đánh giá riêng. |
| Làm bài trên giấy | Nộp đáp án ngắn qua UI. Cách làm tùy chọn, phản hồi và nội dung đã nộp còn sau khi tải lại. |
| Bài tập và mô hình thị giác | Câu hỏi ngắn và lần tạo bài giảng mẫu không sinh bài tập. Đồ thị, công thức và bước giảng có thể liên kết bằng ID. |
| Bảo toàn bảng | Kiểm thử kéo đối tượng, hoàn tác/làm lại, chú thích ngoài trang PDF, khôi phục sau tải lại, ngắt luồng và đổi phiên. |
| Các công cụ nâng cao | Tổng quan học tập vào menu chính. Tab bài giảng, hội thoại, luyện tập, mô phỏng và tài liệu giữ trong panel hiện có. |
| Tốc độ và độ gọn | Lượt hỏi ngắn giảm lượt đọc toàn trang với mock SSE. Kết quả thời gian giữa các loại yêu cầu nằm trong JSON đo riêng. |

## Chạy và tái lập

```powershell
npm --prefix web ci
npm --prefix web run build
uv run classroom
```

Mở `http://127.0.0.1:8765`. Với các bài kiểm tra Windows, đặt `PYTHONUTF8=1` và trỏ `UV_CACHE_DIR`, `TEMP`, `TMP` vào thư mục ghi được. Dùng một bản build hoàn tất trong suốt các lượt Chromium.

```powershell
$env:PYTEST_ADDOPTS = '--basetemp outputs/wave5-runtime/pytest-final -o cache_dir=outputs/wave5-runtime/pytest-cache'
uv run pytest -q
$changed = @(git diff --name-only -- '*.py') + @(git ls-files --others --exclude-standard -- '*.py')
uv run ruff check --no-cache @changed
npm --prefix web run typecheck
npm --prefix web run build
uv run --no-sync python tests/e2e_browser_smoke.py
uv run --no-sync python tests/e2e_browser_scenarios.py
uv run --no-sync python tests/e2e_browser_wave5.py --bundle outputs/wave5-frozen/dist
uv run --no-sync python tests/e2e_render_readiness.py
uv run --no-sync python outputs/wave5-runtime/browser_navigation_probe.py
uv run --no-sync python scripts/benchmark_tutor_runtime.py --repeat 3
uv run --no-sync python scripts/eval_tutor_live.py --dataset tests/fixtures/tutor_wave5_vi.json
```

Lệnh đánh giá cuối kiểm tra chốt xác nhận và thoát mã `2` trước khi gọi API. Dataset có 10 ca tiếng Việt từ số học đến kiến thức đại học. Khi có quyền dùng nhà cung cấp, thêm `--confirm-paid-api` để thu câu trả lời và so sánh với tiêu chí của từng ca.

## Phạm vi kiểm chứng

- **VERIFIED** · Pytest 213 kiểm thử, mã `0`. Ruff trên toàn bộ mô-đun Python thay đổi, mã `0`. Typecheck và build Vite, mỗi lệnh mã `0`. Chromium smoke 11/11, C/E/F/G 21/21 và kiểm thử xác nhận kết xuất, mỗi chương trình mã `0`.
- **VERIFIED** · Luồng Wave 5 trên Chromium, mã `0`, với 14 lượt yêu cầu mock. Lượt bổ sung kiểm tra bước giảng chuyển sang trang đích, quay về trang trước và đổi kích thước hộp chữ khi đang ở Chat, mã `0`.
- **PARTIALLY IMPLEMENTED** · Bố cục theo vùng trống, công thức, đồ thị, chú thích và viewport đầu bài đã được cải thiện. Căn đồng loạt dấu bằng và đánh giá mức độ chồng lấn của bài giảng dài vẫn cần kiểm thử riêng.
- **IMPLEMENTED BUT UNVERIFIED** · Bộ tiêu chí chất lượng cho nhà cung cấp về độ chính xác, đúng trình độ, tuân thủ độ ngắn và giữ đúng mức gợi ý. Lượt chạy định tính với nhà cung cấp thật cần cấu hình và xác nhận chi phí.
- **NOT IMPLEMENTED** · Chọn chính xác một ký hiệu hoặc một nhánh biểu thức trong KaTeX. Lựa chọn hiện tại hoạt động ở cấp đối tượng hoặc vùng.

## Hiệu năng với SSE giả lập

Ba lượt mỗi ca, chạy cục bộ không trình duyệt. Hai chương trình benchmark của bản gốc và bản cập nhật thoát mã `0`. Thời gian dưới đây là trung vị của lượt đo cuối.

| Ca | Đọc toàn trang trước → sau | Gọi mô hình trước → sau | Hoàn tất trước → sau (ms) |
| --- | ---: | ---: | ---: |
| Định nghĩa | 2 → 0 | 1 → 1 | 143 → 71 |
| Hỏi tại sao tại vùng chọn | 2 → 0 | 1 → 1 | 94 → 71 |
| Hỏi công thức đã chọn | 2 → 0 | 1 → 1 | 113 → 56 |
| Vẽ đồ thị | 5 → 2 | 2 → 2 | 271 → 137 |
| Bắt đầu bài giảng | 11 → 2 | 6 → 4 | 294 → 128 |
| Hỏi tiếp bài đang học | 2 → 0 | 1 → 1 | 96 → 52 |
| Kiểm tra đáp án qua hội thoại | 3 → 0 | 2 → 2 | 1762 → 975 |
| Giải thích vùng PDF | 3 → 0 | 2 → 2 | 253 → 90 |

Yêu cầu đầu tiên của câu hỏi tại vùng chọn giảm từ 10.495 xuống 5.715 byte. Yêu cầu đầu tiên của bài giảng tăng từ 3.228 lên 12.008 byte khi gửi sẵn công cụ. Thời gian dao động giữa các lần chạy. Kết quả này đo runtime với mock SSE. Độ trễ và chất lượng của nhà cung cấp thật cần đo riêng. [Dữ liệu baseline](../outputs/wave5-performance/baseline.json) · [Dữ liệu bản cập nhật](../outputs/wave5-performance/final.json)

Một lượt của luồng trình duyệt với mock và bộ công cụ đầy đủ ghi nhận 867 ms đến câu trả lời ngắn, 952 ms đến giải thích tại vùng chọn và 35 ms cho chấm đáp án ngắn. Chấm đáp án tại tab Luyện tập dùng trình kiểm chứng cục bộ, với 0 lượt gọi nhà cung cấp. [Số đo Chromium](../outputs/wave5-after/mock-performance.json)

## Ảnh trước và sau

| Bước | Trước | Sau |
| --- | --- | --- |
| Mở bảng | [Máy tính](../outputs/wave5-before/launch-1440x900.png) | [Máy tính](../outputs/wave5-after/launch-1440x900.png) · [Tablet](../outputs/wave5-after/launch-768x1024.png) · [Điện thoại](../outputs/wave5-after/launch-390x844.png) |
| Tạo bảng | [Hộp thoại cũ](../outputs/wave5-before/new-board.png) | [Hộp thoại một câu hỏi](../outputs/wave5-after/new-board.png) |
| Hỏi tại vùng chọn | [Điểm xuất phát](../outputs/wave5-before/contextual-why.png) | [Hỏi tại công thức](../outputs/wave5-after/contextual-why.png) |
| Luyện tập | [Bảng bài tập](../outputs/wave5-before/practice.png) | [Nộp đáp án ngắn](../outputs/wave5-after/practice-feedback.png) |
| Đọc PDF | [Chú thích trên tài liệu](../outputs/wave5-before/e_document.png) | [Chú thích cạnh trang](../outputs/wave5-after/document.png) |

[Điều hướng liên trang](../outputs/wave5-after/cross-page.png) · [Đổi kích thước hộp chữ](../outputs/wave5-after/resize.png) · [Đồ thị đã kết xuất](../outputs/wave5-after/rendered-graph.png)

## Tệp thay đổi theo luồng

- Bảng và giao diện · `web/src/App.tsx`, `api.ts`, `studio.css`, `utils/lectureLinks.ts`, `components/{Modals,TopBar,RightPanel,ContextToolbar,PracticePanel,WhiteboardCanvas}.tsx`.
- Kết xuất · `web/src/components/widgets/{BoardSimulationFrame,RenderCommit,PlotWidget,WidgetRegistry}.tsx`, `visualization-engine/core/sim-sdk.js`, `simulations/derivative-tangent.html`.
- Runtime và dạy học · `whiteboard/openai_agent.py`, `agent_policy.py`, `agent/{context_builder,render_wait}.py`, `pedagogy/{controller,intent}.py`, `tools/registry.py`, `context.py`.
- Dữ liệu và API · `whiteboard/{db,db_lectures,db_learning,layout,math_verifier}.py`, `routers/{board,classroom,learning}.py`.
- Kiểm tra · `tests/e2e_browser_{scenarios,wave5}.py`, `tests/e2e_render_readiness.py`, `tests/test_{agent_render_integration,board_first_teaching,layout_spatial,math_verifier,render_ack_runtime,tool_registry,wave5_legacy_exercise}.py`, `tests/fixtures/tutor_wave5_vi.json`, `scripts/{benchmark_tutor_runtime,eval_tutor_live}.py`.
