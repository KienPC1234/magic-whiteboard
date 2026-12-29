---
description: Quy tắc quản lý môi trường Python bằng uv trong workspace học tập.
---

# Quy tắc môi trường Python với uv

1. Mọi lệnh Python phải thực thi qua `uv run ...` (ví dụ: `uv run python -c "..."`, `uv run python tools/script.py`).
2. Không bao giờ cài package vào Python global (`pip install` ngoài `uv`).
3. Không yêu cầu người học kích hoạt `.venv` thủ công.
4. Thêm thư viện core vào `pyproject.toml` qua `uv add <pkg>` và cập nhật `uv.lock`.
5. Các nhóm thư viện nặng (`viz`, `interactive`, `physics`, `animation`) chỉ được cài qua `uv sync --extra <group>` khi bài học thực sự cần đến chúng.
