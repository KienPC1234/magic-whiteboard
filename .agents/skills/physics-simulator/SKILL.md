---
name: physics-simulator
description: >-
  Thiết kế và xây dựng mô phỏng Vật lý tương tác có chuyển động trực quan,
  vector đại lượng (lực, vận tốc, gia tốc), hệ tọa độ, đơn vị đo, đồ thị theo
  thời gian và kiểm chứng vật lý/sai số số học. Kích hoạt khi người học muốn mô
  phỏng hiện tượng vật lý (cơ học, dao động, sóng, điện từ, quang học, nhiệt
  động lực học).
---

# Physics Simulator

Xây dựng các thí nghiệm ảo trực quan, chính xác về mặt vật lý và có thể thao tác trực tiếp để kết nối hiện tượng thực tế với phương trình vật lý.

## Điều kiện kích hoạt

- Người học yêu cầu mô phỏng hiện tượng vật lý: chuyển động thẳng, rơi tự do, ném xiên, định luật Newton, ma sát, mặt phẳng nghiêng, công và năng lượng, động lượng và va chạm, chuyển động tròn, dao động điều hòa, con lắc đơn, con lắc lò xo, sóng cơ, giao thoa, điện trường, từ trường, mạch điện, quang học, nhiệt động lực học.
- Khi cần làm rõ sự khác biệt giữa mô hình lý tưởng và mô hình thực tế (ví dụ: bỏ qua sức cản không khí so với có sức cản; xấp xỉ góc nhỏ so với phương trình phi tuyến của con lắc đơn).

## Quy trình thực hiện

1. **Xác định mô hình vật lý và giả thiết**:
   - Viết rõ hệ phương trình chuyển động hoặc định luật chi phối.
   - Nêu minh bạch các **giả thiết của mô hình** (ví dụ: bỏ qua lực cản không khí, dây không giãn khối lượng không đáng kể, gia tốc trọng trường g không đổi).
   - Kiểm tra thứ nguyên và đơn vị bằng `pint` qua `uv run` nếu công thức phức tạp.
2. **Chọn bộ giải số ổn định**:
   - Tránh Euler hiện thô cho hệ bảo toàn năng lượng (con lắc, lò xo, quỹ đạo hấp dẫn) vì năng lượng sẽ trôi tăng dần.
   - Ưu tiên **Runge-Kutta bậc 4 (RK4)** hoặc **Velocity Verlet / Symplectic Euler** với bước thời gian cố định `dt` nhỏ (ví dụ `dt <= 0.005s` hoặc sub-stepping theo frame).
   - Kiểm tra độ bảo toàn năng lượng hoặc đối chiếu nghiệm giải tích bằng `scipy.integrate.solve_ivp` qua `uv run`.
3. **Tiêu chuẩn bắt buộc cho mô phỏng Vật lý tương tác**:
   - Chuyển động trực quan theo thời gian thực trên hệ tọa độ rõ ràng có chia vạch và đơn vị SI (m, s, m/s, m/s², N, J, rad).
   - Tùy chọn bật/tắt các **vector** (vận tốc v, gia tốc a, trọng lực P, lực căng T, lực ma sát F_ms) với màu sắc phân biệt nhất quán.
   - Điều khiển: Play, Pause, **Step** (xem từng bước thời gian nhỏ), Reset, chỉnh tốc độ phát (0.25x, 0.5x, 1x).
   - Thanh trượt thay đổi thông số vật lý (v₀, góc α, g, khối lượng m, chiều dài L, hệ số ma sát μ, hệ số cản).
   - **Đồ thị đại lượng theo thời gian** đồng bộ với chuyển động (ví dụ: x(t), y(t), v(t), động năng/thế năng/cơ năng).
   - Khung hiển thị công thức (KaTeX), giả thiết mô hình và giải thích mối liên hệ giữa hiện tượng quan sát được với công thức.
4. **Kiểm chứng và bàn giao**:
   - Kiểm tra tính hợp lý vật lý (năng lượng bảo toàn trong giới hạn sai số số học, tầm xa ném xiên đạt cực đại tại 45° khi không có cản và y₀ = 0, chu kỳ con lắc tăng nhẹ khi góc lệch lớn).
   - Lưu file HTML độc lập trong `simulations/` và gửi đường dẫn cho người học kèm 2 đến 3 thí nghiệm nhỏ gợi ý để họ tự kiểm chứng.

## Tài nguyên liên quan

- Mô phỏng mẫu: `simulations/projectile-motion.html`, `simulations/simple-pendulum.html`
- Kiểm chứng số học và đơn vị: `.agents/skills/scientific-computing/SKILL.md`
- Giao diện tương tác: `.agents/skills/interactive-learning/SKILL.md`
