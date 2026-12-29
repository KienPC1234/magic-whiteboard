/* Shared minimal SDK for AI Learning Workspace interactive simulations.
 * Zero dependencies. Served at /engine/core/sim-sdk.js by FastAPI and Vite proxy.
 * Allows new simulations to focus solely on math/physics kernels instead of boilerplate.
 */
(function (global) {
  "use strict";

  function setupCanvas(canvas, onResize) {
    var ctx = canvas.getContext("2d");
    var size = { width: 0, height: 0, dpr: window.devicePixelRatio || 1 };

    function measure() {
      var rect = canvas.getBoundingClientRect();
      var dpr = window.devicePixelRatio || 1;
      var w = Math.max(1, Math.round(rect.width));
      var h = Math.max(1, Math.round(rect.height));
      size.width = w;
      size.height = h;
      size.dpr = dpr;
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      if (typeof onResize === "function") onResize(size);
    }

    measure();
    if (typeof ResizeObserver !== "undefined") {
      var ro = new ResizeObserver(measure);
      ro.observe(canvas);
    } else {
      window.addEventListener("resize", measure);
    }

    return {
      canvas: canvas,
      ctx: ctx,
      getSize: function () { return size; },
      resize: measure,
    };
  }

  function rk4Step(state, t, dt, deriv) {
    var n = state.length;
    var k1 = deriv(state, t);
    var tmp = new Array(n);
    for (var i = 0; i < n; i++) tmp[i] = state[i] + 0.5 * dt * k1[i];
    var k2 = deriv(tmp, t + 0.5 * dt);
    for (var j = 0; j < n; j++) tmp[j] = state[j] + 0.5 * dt * k2[j];
    var k3 = deriv(tmp, t + 0.5 * dt);
    for (var m = 0; m < n; m++) tmp[m] = state[m] + dt * k3[m];
    var k4 = deriv(tmp, t + dt);
    var out = new Array(n);
    for (var k = 0; k < n; k++) {
      out[k] = state[k] + (dt / 6) * (k1[k] + 2 * k2[k] + 2 * k3[k] + k4[k]);
    }
    return out;
  }

  function drawGrid(ctx, w, h, step, color) {
    step = step || 32;
    ctx.save();
    ctx.strokeStyle = color || "rgba(148, 163, 184, 0.25)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (var x = step; x < w; x += step) {
      ctx.moveTo(x + 0.5, 0);
      ctx.lineTo(x + 0.5, h);
    }
    for (var y = step; y < h; y += step) {
      ctx.moveTo(0, y + 0.5);
      ctx.lineTo(w, y + 0.5);
    }
    ctx.stroke();
    ctx.restore();
  }

  function drawArrow(ctx, x1, y1, x2, y2, opts) {
    opts = opts || {};
    var color = opts.color || "#2563eb";
    var width = opts.width || 2;
    var head = opts.headSize || 9;
    var angle = Math.atan2(y2 - y1, x2 - x1);

    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = width;
    if (opts.dashed) ctx.setLineDash([5, 4]);
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - head * Math.cos(angle - Math.PI / 6), y2 - head * Math.sin(angle - Math.PI / 6));
    ctx.lineTo(x2 - head * Math.cos(angle + Math.PI / 6), y2 - head * Math.sin(angle + Math.PI / 6));
    ctx.closePath();
    ctx.fill();
    if (opts.label) {
      ctx.font = opts.font || "600 12px system-ui, sans-serif";
      ctx.fillText(opts.label, x2 + 6, y2 - 4);
    }
    ctx.restore();
  }

  function drawAxes(ctx, w, h, opts) {
    opts = opts || {};
    var pad = opts.pad || { l: 44, r: 18, t: 20, b: 30 };
    ctx.save();
    ctx.strokeStyle = opts.color || "#475569";
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(pad.l, pad.t);
    ctx.lineTo(pad.l, h - pad.b);
    ctx.lineTo(w - pad.r, h - pad.b);
    ctx.stroke();
    ctx.fillStyle = opts.labelColor || "#334155";
    ctx.font = "600 11px system-ui, sans-serif";
    if (opts.yLabel) {
      ctx.textAlign = "left";
      ctx.fillText(opts.yLabel, pad.l + 6, pad.t + 6);
    }
    if (opts.xLabel) {
      ctx.textAlign = "right";
      ctx.fillText(opts.xLabel, w - pad.r, h - 8);
    }
    ctx.restore();
  }

  function drawSeries(ctx, points, mapX, mapY, opts) {
    if (!points || points.length < 2) return;
    opts = opts || {};
    ctx.save();
    ctx.strokeStyle = opts.color || "#2563eb";
    ctx.lineWidth = opts.width || 2;
    if (opts.dashed) ctx.setLineDash([5, 4]);
    ctx.beginPath();
    for (var i = 0; i < points.length; i++) {
      var x = mapX(points[i], i);
      var y = mapY(points[i], i);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    }
    ctx.stroke();
    ctx.restore();
  }

  function bindBridge(simId, onAction, getState) {
    window.addEventListener("message", function (event) {
      if (event.origin !== window.location.origin) return;
      var msg = event.data;
      if (!msg || msg.type !== "wb_sim_action") return;
      if (msg.target && msg.target !== "*" && msg.target !== simId) return;
      var params = msg.params || {};
      try {
        onAction(params, msg);
        if (window.parent && window.parent !== window) {
          window.parent.postMessage(
            {
              type: "wb_sim_state",
              simId: simId,
              state: typeof getState === "function" ? getState() : params,
            },
            window.location.origin
          );
        }
      } catch (err) {
        if (window.console && console.warn) {
          console.warn("[SimSDK] action error:", err);
        }
      }
    });

    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: "wb_sim_ready", simId: simId }, window.location.origin);
    }
  }

  global.SimSDK = {
    version: "1.0.0",
    setupCanvas: setupCanvas,
    rk4Step: rk4Step,
    drawGrid: drawGrid,
    drawArrow: drawArrow,
    drawAxes: drawAxes,
    drawSeries: drawSeries,
    bindBridge: bindBridge,
  };
})(window);
