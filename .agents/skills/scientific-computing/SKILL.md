---
name: scientific-computing
description: >-
  Thực hiện tính toán khoa học, phân tích số, giải phương trình vi phân, tính
  toán độ chính xác cao, kiểm tra thứ nguyên vật lý và phân tích sai số bằng
  SymPy, NumPy, SciPy, mpmath, Pandas và Pint thông qua uv run. Kích hoạt khi
  cần xác minh tính toán phức tạp, kiểm tra đơn vị vật lý hoặc chạy thí nghiệm
  số học.
---

# Scientific Computing

Cung cấp năng lực tính toán chính xác và kiểm chứng độc lập bằng Python trong môi trường `uv` của workspace, đảm bảo không bao giờ dựa vào ước đoán nhẩm của mô hình ngôn ngữ cho các bài toán khoa học.

## Điều kiện kích hoạt

- Giải phương trình đại số phức tạp, tích phân suy rộng, chuỗi Taylor, phương trình vi phân thường (ODE), hệ tuyến tính kích thước lớn.
- Tính toán cần độ chính xác cao hơn IEEE 754 float64 (dùng `mpmath`).
- Kiểm tra thứ nguyên và chuyển đổi đơn vị Vật lý/Hóa học (dùng `pint`).
- Phân tích thống kê, kiểm định giả thuyết, mô phỏng Monte Carlo, hồi quy.
- Đối chiếu nghiệm số trong mô phỏng HTML/JS với nghiệm giải tích hoặc bộ giải `scipy.integrate`.

## Quy trình thực hiện

1. **Chọn thư viện đúng nhiệm vụ**:
   - **SymPy**: tính toán ký hiệu chính xác (đạo hàm, tích phân, giới hạn, khai triển chuỗi, nghiệm đại số, ma trận ký hiệu).
   - **NumPy**: tính toán mảng, đại số tuyến tính số, biến đổi Fourier, sinh số ngẫu nhiên.
   - **SciPy**: giải ODE (`scipy.integrate.solve_ivp`), tối ưu hóa (`scipy.optimize`), tích phân số (`scipy.integrate.quad`), phân phối xác suất (`scipy.stats`).
   - **mpmath**: số học dấu phẩy động độ chính xác tùy ý (`mp.dps = 50`).
   - **Pint**: quản lý đơn vị vật lý (`ureg = pint.UnitRegistry()`) và phát hiện lỗi sai thứ nguyên ngay lập tức.
   - **Pandas**: xử lý bảng dữ liệu thí nghiệm hoặc bài toán thống kê.
2. **Thực thi qua `uv run`**:
   - Với kiểm tra nhanh: `uv run python -c "..."`.
   - Với bài phân tích dài hoặc tái sử dụng: viết script sạch trong `tools/` hoặc `outputs/` và chạy `uv run python tools/<script>.py`.
3. **Kiểm chứng chéo và phân biệt bản chất kết quả**:
   - Luôn tách bạch rõ trong phần giải thích cho người học:
     - **Kết quả chính xác** (ví dụ: `π²/6`).
     - **Kết quả gần đúng** kèm sai số ước lượng (ví dụ: `1.64493407 ± 1e-8`).
     - **Giả thiết mô hình** và điều kiện hội tụ của phương pháp số.
   - Không bao giờ bịa đặt kết quả chạy code; chỉ báo cáo đúng output quan sát được từ terminal.

## Ví dụ kiểm tra đơn vị và giải ODE

```powershell
uv run python -c "import pint; u = pint.UnitRegistry(); L = 1.0*u.meter; g = 9.81*u.meter/u.second**2; T = 2*3.141592653589793*(L/g)**0.5; print(T.to('second'))"
```

## Tài nguyên liên quan

- Quy tắc môi trường `uv`: `.agents/rules/uv-environment.md`
- Script kiểm chứng mẫu: `tools/verify_demos.py`
- Giải bài tập toán: `.agents/skills/math-solver/SKILL.md`
