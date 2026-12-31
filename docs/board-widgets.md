# Widget nền tảng của MagicBoard

Ưu tiên dùng **6 công cụ nền tảng** dưới đây thay vì tạo widget riêng cho từng bài học. Chỉ gọi preset chuyên biệt (qua `get_simulation_catalog`) khi cần mô phỏng vật lý/giải tích chuyên sâu đã có sẵn.

## Bảng chọn nhanh

| Nhu cầu | Công cụ | Ngữ cảnh gia sư nhận được |
| --- | --- | --- |
| Quy trình ngắn, cần chọn từng khối trên bảng | `add_flowchart` với `labels` | ID, nhãn từng khối và bước giảng |
| Sơ đồ phân nhánh, luồng, trạng thái, class, ER, mindmap | `add_mermaid_diagram` (`title`, `source`) | Mã Mermaid (hỗ trợ `flowchart`, `graph`, `sequenceDiagram`, `stateDiagram-v2`, `classDiagram`, `erDiagram`, `mindmap`, tự theo theme sáng/tối) |
| Đồ thị số liệu, hàm số, cột, miền, phân tán | `add_plot` | Tiêu đề, trục, series, `referenceLines` tùy chọn |
| Trình diễn từng bước / giải thích từng pha / đoạn mã | `add_simulation` với `simKey: "step-sequence"` | Bước hiện tại, tiêu đề và nội dung đang mở |
| Bảng so sánh, số liệu, bảng biến thiên hoặc ma trận | `add_simulation` với `simKey: "data-table"` | Hàng/cột đang chọn, số hàng và số cột |
| Flashcard lật đáp án hoặc câu hỏi trắc nghiệm trên bảng | `add_simulation` với `simKey: "recall-card"` | Mục đang xem, phương án đã chọn và kết quả đúng/sai |
| Khám phá công thức bất kỳ bằng thanh trượt tham số | `add_simulation` với `simKey: "formula-explorer"` | Giá trị hiện tại của từng tham số |
| Mô phỏng chuyên biệt có sẵn (con lắc, ném xiên, tiếp tuyến, Riemann...) | `get_simulation_catalog`, rồi `add_simulation` | Trạng thái thực tế của mô phỏng |

Tạo phần giải thích trước khi chèn hình liên quan. Khi bài có nhiều bước, truyền `lectureStepId` để người học bấm vào khối và mở đúng lời giảng. Dùng `highlightIds` khi một bước giải thích trực tiếp một phần tử đã có.

## Mẫu gọi JSON cho 4 widget nền tảng

### 1. `step-sequence` (theo bước)

```json
{
  "simKey": "step-sequence",
  "title": "Các bước giải phương trình",
  "lectureStepId": "<ID bước>",
  "params": {
    "index": 0,
    "steps": [
      {"title": "Đọc đầu vào", "body": "Xác định dữ liệu và điều kiện."},
      {"title": "Biến đổi", "body": "Quan sát biểu thức sau phép biến đổi.", "code": "2x = 8 => x = 4"},
      {"title": "Kiểm tra", "body": "Thay nghiệm ngược lại vào phương trình gốc."}
    ]
  }
}
```

Cập nhật bước từ bài giảng hoặc agent: `set_simulation_params(elementId, {"index": 1})`.

### 2. `data-table` (bảng / so sánh / ma trận)

```json
{
  "simKey": "data-table",
  "title": "So sánh tìm kiếm tuyến tính và nhị phân",
  "params": {
    "mode": "compare",
    "headers": ["Tiêu chí", "Tuyến tính", "Nhị phân"],
    "rows": [
      ["Điều kiện mảng", "Không cần sắp xếp", "Bắt buộc đã sắp xếp"],
      ["Thời gian", "O(n)", "O(log n)"]
    ],
    "highlightRow": 1,
    "highlightCells": [{"row": 1, "col": 2, "color": "#10b981"}],
    "caption": "Bấm vào hàng hoặc cột để làm nổi bật khi thảo luận."
  }
}
```

Với ma trận, đặt `"mode": "matrix"`, bỏ `headers` và chỉ truyền `rows` (tối đa 40 hàng × 16 cột).

### 3. `recall-card` (flashcard / trắc nghiệm)

Chế độ trắc nghiệm (`"mode": "quiz"`):

```json
{
  "simKey": "recall-card",
  "title": "Kiểm tra nhanh đạo hàm",
  "params": {
    "mode": "quiz",
    "index": 0,
    "items": [
      {
        "prompt": "Đạo hàm của f(x) = x³ là gì?",
        "options": ["x²", "3x²", "3x", "x³/3"],
        "answerIndex": 1,
        "explanation": "Quy tắc lũy thừa: (xⁿ)' = n·xⁿ⁻¹."
      }
    ]
  }
}
```

Chế độ flashcard (`"mode": "flashcard"`): dùng `{prompt, answer, hint?, explanation?, lang?}` (tối đa 32 mục). Có hỗ trợ đọc giọng nói trình duyệt nếu có `speechSynthesis`.

### 4. `formula-explorer` (thanh trượt công thức tổng quát)

```json
{
  "simKey": "formula-explorer",
  "title": "Định luật Ôm",
  "params": {
    "formulaNote": "I = U / R, P = U² / R",
    "sliders": [
      {"key": "U", "label": "Hiệu điện thế U", "min": 1, "max": 24, "step": 0.5, "value": 12, "unit": "V"},
      {"key": "R", "label": "Điện trở R", "min": 1, "max": 20, "step": 0.5, "value": 4, "unit": "Ω"}
    ],
    "outputs": [
      {"label": "Cường độ dòng điện I", "expr": "U / R", "unit": "A", "digits": 2},
      {"label": "Công suất P", "expr": "(U * U) / R", "unit": "W", "digits": 2}
    ]
  }
}
```

`expr` chỉ hỗ trợ `+ - * / ^`, ngoặc, hằng `pi`/`e`, các hàm `sin, cos, tan, asin, acos, atan, sqrt, abs, exp, log, log10, pow, min, max, floor, ceil, round`, và các `key` của `sliders`. Để đổi nhanh giá trị từ agent: `set_simulation_params(elementId, {"values": {"U": 6}})`.

## Quy tắc cập nhật trạng thái

- Mọi widget nền tảng đều dùng `useSimulationParams`: gửi patch nhỏ qua `set_simulation_params` sẽ **merge** vào trạng thái hiện tại, không làm mất dữ liệu cũ (`steps`, `rows`, `items`, `sliders`, `code`, `cards`).
- `PlotWidget` hỗ trợ cả trục số lẫn trục phân loại (chuỗi), tự lọc điểm không hợp lệ trên `scatter`, bật/tắt series bằng click `Legend` (kể cả `bar`), và đường tham chiếu `referenceLines`.
- `MermaidWidget` chặn directive `%%{` và giới hạn 8.000 ký tự vì lý do an toàn.

## Thêm widget mới trong repo

- Trước khi tạo widget mới, kiểm tra xem dữ liệu có thể biểu diễn bằng `step-sequence`, `data-table`, `recall-card`, `formula-explorer`, `add_plot` hoặc `add_mermaid_diagram` hay không.
- Nếu thực sự cần tương tác vật lý/canvas riêng: dùng `useSimulationParams` (React) đăng ký lazy trong [WidgetRegistry.tsx](../web/src/components/widgets/WidgetRegistry.tsx), hoặc [SimSDK template](../visualization-engine/templates/sim-template.html) (HTML).
- Khai báo mục mới trong [registry.json](../visualization-engine/core/registry.json) với `id` ổn định, `widgetKey`, `defaultParams`, `parameters` và `parameterHelp`. Preset chỉ dùng cho 1 bài học cụ thể gắn `catalog: "legacy"`.
