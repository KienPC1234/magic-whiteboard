# Visualization Engine

Runtime dùng chung cho các mô phỏng tương tác trong `simulations/`, được FastAPI phục vụ tại `/engine` (và template chuẩn tại `/engine/templates/sim-template.html`).

## Tệp cốt lõi

- `core/sim-sdk.js` (`v1.2.0`): SDK JS không dependency, expose `window.SimSDK`:
  - `SimSDK.setupCanvas(canvas, onResize)`: tự động scale DPR và lắng nghe `ResizeObserver`.
  - `SimSDK.rk4Step(state, t, dt, deriv)`: bộ tích phân vi phân RK4 dùng chung.
  - `SimSDK.drawGrid(ctx, w, h, step, color)`: vẽ lưới nền.
  - `SimSDK.drawAxes(ctx, w, h, opts)`: vẽ trục tọa độ kèm nhãn.
  - `SimSDK.drawArrow(ctx, x1, y1, x2, y2, opts)`: vẽ vector mũi tên.
  - `SimSDK.drawSeries(ctx, points, mapX, mapY, opts)`: vẽ đường đồ thị chuỗi dữ liệu.
  - `SimSDK.applyTheme(theme)`: đặt `data-theme="dark" | "light"` trên `documentElement`.
  - `SimSDK.bindBridge(simId, onAction, getState)`: kết nối `postMessage` 2 chiều cùng origin; trả về `{ emitState, setTheme }`.
  - `SimSDK.createControls(container, schema, state, onChange)`: sinh thanh trượt (`range`) / danh sách (`select`) tự động và trả về `{ sync }` để đồng bộ UI khi nhận lệnh từ AI hoặc Lecture Script.
- `core/studio-tokens.css` dùng chung màu, nền và kiểu chữ với Whiteboard. `core/sim-theme.css` định dạng khung mô phỏng, Canvas, nhóm điều khiển và ô kết quả ở cả chế độ sáng và tối.
- Tab **Mô phỏng** trên Whiteboard đọc danh mục, lọc theo môn và mở mô phỏng để chạy thử trước khi chèn. Trường `goal` trong danh mục mô tả điều người học có thể quan sát hoặc thay đổi.
- `core/registry.json` (`v1.2.0`): danh mục mô phỏng tái sử dụng, tham số, `templateUrl`, và cờ `supportsPostMessage`.
- `templates/sim-template.html`: file khởi đầu chuẩn cho mô phỏng mới (có sẵn KaTeX, dark mode, KPI, `createControls`, và đồng bộ 2 chiều).

[Hướng dẫn dành cho agent](../docs/whiteboard-agent.md) có ví dụ lệnh chèn và cách tạo nút thử nghiệm trong bài giảng.

## Widget React trong Whiteboard

- **Matter.js** (`matter-physics`) mô phỏng con lắc, ném xiên và va chạm 2D. Bộ giải chạy theo bước thời gian cố định. Widget hiển thị độ cao và tốc độ theo đơn vị SI.
- **Mafs** (`mafs-wave`) vẽ đồ thị dao động, sóng và phép cộng vector tương tác. Preset `mafs-function-transform` cho phép so sánh hàm gốc với y = a·f(x − h) + k.
- Danh mục nhóm các cấu hình Matter.js và Mafs theo `widgetKey`, với từng chế độ đặt sẵn trong `defaultParams`. Whiteboard tải thư viện tương ứng khi chạy thử hoặc chèn. Bản chạy thử native chuyển cấu hình hiện tại sang widget khi chèn.
- Nút trong bài giảng có thể nhắm vào mã mô phỏng hoặc ID của một đối tượng trên bảng. Mỗi widget gửi trạng thái theo ID đối tượng để chat phân biệt các bản sao.

## Hợp đồng `postMessage` 2 chiều

| Chiều | `type` | Payload chính | Mục đích |
| --- | --- | --- | --- |
| Whiteboard -> Sim | `wb_sim_action` | `{ target, params }` | Điều khiển mô phỏng theo `simKey`/`simId`/`src` |
| Whiteboard -> Sim | `wb_sim_theme` | `{ theme: "light" \| "dark" }` | Đồng bộ giao diện sáng/tối |
| Sim -> Whiteboard | `wb_sim_ready` | `{ simId, state }` | Báo iframe sẵn sàng và gửi trạng thái ban đầu |
| Sim -> Whiteboard | `wb_sim_state` | `{ simId, state }` | Báo thông số mới (đã throttle 120ms) để đính kèm vào `activeSimStates` khi chat với AI |

## Quy trình tạo mô phỏng mới

1. Sao chép `visualization-engine/templates/sim-template.html` sang `simulations/<ten-mo-phong>.html`.
2. Đổi `SIM_ID` và khai báo `schema` cho `SimSDK.createControls`.
3. Gọi `bridge.emitState(snapshot())` trong callback `onChange` và khi nhấn nút hành động.
4. Đăng ký entry mới vào `visualization-engine/core/registry.json` (có `parameters` và `supportsPostMessage: true`).
5. Kiểm tra cú pháp JS của thẻ `<script>` bằng `node --check`.
