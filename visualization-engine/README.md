# Visualization Engine

Runtime dung chung cho cac mo phong tuong tac trong `simulations/`, duoc FastAPI phuc vu tai `/engine`.

## Tep cot loi

- `core/sim-sdk.js`: SDK JS khong dependency, expose `window.SimSDK`:
  - `SimSDK.setupCanvas(canvas, onResize)`: tu dong scale DPR va lang nghe `ResizeObserver`.
  - `SimSDK.rk4Step(state, t, dt, deriv)`: bo tich phan vi phan RK4 dung chung.
  - `SimSDK.drawGrid(ctx, w, h, step, color)`: ve luoi nen.
  - `SimSDK.drawAxes(ctx, w, h, opts)`: ve truc toa do kem nhan.
  - `SimSDK.drawArrow(ctx, x1, y1, x2, y2, opts)`: ve vector mui ten.
  - `SimSDK.drawSeries(ctx, points, mapX, mapY, opts)`: ve duong do thi chuoi du lieu.
  - `SimSDK.bindBridge(simId, onAction, getState)`: nhan lenh `wb_sim_action` qua `postMessage` cung origin va gui `wb_sim_ready` / `wb_sim_state`.
- `core/sim-theme.css`: CSS tokens va layout card/control/KPI dung chung.
- `core/registry.json`: Danh muc mo phong, tham so va trang thai ho tro `postMessage`.

## Cach tao mo phong moi gon nhe

```html
<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <link rel="stylesheet" href="/engine/core/sim-theme.css" />
</head>
<body class="sim-body">
  <div class="sim-shell">
    <div class="sim-card"><canvas id="c" class="sim-canvas"></canvas></div>
    <div class="sim-card" id="controls"></div>
  </div>
  <script src="/engine/core/sim-sdk.js"></script>
  <script>
    const view = SimSDK.setupCanvas(document.getElementById("c"), draw);
    SimSDK.bindBridge("my-sim", (p) => { Object.assign(state, p); draw(); }, () => state);
  </script>
</body>
</html>
```
