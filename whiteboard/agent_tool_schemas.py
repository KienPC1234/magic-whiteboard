"""OpenAI-compatible tool schema definitions for the AI Classroom agent."""

from __future__ import annotations

from typing import Any

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "get_board_state",
            "description": "Đọc danh sách phần tử hiện có trên trang bảng trắng hiện tại.",
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "description": "Lọc theo loại, ví dụ simulation hoặc formula."},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 40},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_formula",
            "description": "Thêm công thức toán/lý (LaTeX KaTeX) lên bảng trắng.",
            "parameters": {
                "type": "object",
                "properties": {
                    "latex": {"type": "string", "description": "Biểu thức LaTeX không kèm $$"},
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "strokeColor": {"type": "string"},
                    "fillColor": {"type": "string"},
                    "fontSize": {"type": "number"},
                },
                "required": ["latex"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_text",
            "description": "Thêm tiêu đề hoặc văn bản lên bảng trắng (hỗ trợ Markdown và LaTeX KaTeX `$...$`, `$$...$$`).",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "strokeColor": {"type": "string"},
                    "fontSize": {"type": "number"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "annotate_selection",
            "description": "Tạo ghi chú giải thích (sticky note hỗ trợ Markdown/KaTeX) tự động đặt ở khoảng trống ngay bên cạnh vùng/phần tử học sinh đang chọn trên bảng, kèm mũi tên nối từ vùng chọn tới ghi chú.",
            "parameters": {
                "type": "object",
                "properties": {
                    "noteText": {"type": "string", "description": "Nội dung giải thích ngắn gọn, rõ ý (hỗ trợ $...$)."},
                    "formulaLatex": {"type": "string", "description": "Tùy chọn: công thức LaTeX phụ đặt ngay bên dưới ghi chú."},
                    "drawArrow": {"type": "boolean", "description": "Có vẽ mũi tên nối từ phần tử đang chọn tới ghi chú hay không (mặc định true)."},
                    "fillColor": {"type": "string"},
                },
                "required": ["noteText"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_sticky",
            "description": "Thêm ghi chú màu (sticky note) lên bảng trắng (hỗ trợ Markdown và LaTeX KaTeX `$...$`, `$$...$$`).",
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "fillColor": {"type": "string"},
                    "strokeColor": {"type": "string"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_plot",
            "description": "Thêm đồ thị tương tác Recharts lên bảng trắng từ dãy tọa độ x và các series y.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "x": {"type": "array", "items": {"type": "number"}},
                    "series": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "values": {"type": "array", "items": {"type": ["number", "null"]}},
                                "color": {"type": "string"},
                                "dashed": {"type": "boolean"},
                            },
                            "required": ["label", "values"],
                        },
                    },
                    "xLabel": {"type": "string"},
                    "yLabel": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["title", "x", "series"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_simulation",
            "description": "Chèn mô phỏng tương tác từ thư viện hợp nhất (cả widget native 60fps và mô phỏng HTML5) lên bảng trắng. Gọi get_simulation_catalog nếu chưa rõ simKey.",
            "parameters": {
                "type": "object",
                "properties": {
                    "simKey": {
                        "type": "string",
                        "description": "ID hoặc widgetKey từ get_simulation_catalog (vd: matter-physics, mafs-function-transform, derivative-tangent, riemann-sum, heat-engine-flow).",
                    },
                    "title": {"type": "string"},
                    "params": {
                        "type": "object",
                        "description": "Tham số tùy chọn ghi đè defaultParams của mô phỏng.",
                    },
                },
                "required": ["simKey"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "set_simulation_params",
            "description": "Đổi tham số của mô phỏng đang có trên trang và lưu cấu hình vào bảng. Lấy elementId từ ngữ cảnh hoặc get_board_state.",
            "parameters": {
                "type": "object",
                "properties": {
                    "elementId": {"type": "string"},
                    "params": {"type": "object"},
                },
                "required": ["elementId", "params"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_simulation_catalog",
            "description": "Lấy danh sách tất cả mô phỏng tương tác hiện có trong hệ thống (cả native widget và HTML5) kèm tham số hỗ trợ.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string", "description": "Tùy chọn lọc theo môn (vd: Toán học, Vật lý)."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_math_python",
            "description": "Chạy mã Python trong sandbox an toàn (hỗ trợ sympy, numpy, scipy, mpmath, pint, math) để kiểm chứng kết quả toán học, vật lý hoặc chấm đáp án. Gán kết quả chính vào biến `result` hoặc dùng `print(...)`.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {"type": "string", "description": "Đoạn mã Python thuần cần thực thi."},
                    "purpose": {"type": "string", "description": "Mô tả ngắn mục đích kiểm chứng."},
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_board_visual",
            "description": "Chụp ảnh vùng bảng trắng (hoặc toàn bộ trang hiện tại) kết hợp dữ liệu phần tử và văn bản PDF nền để quan sát nét vẽ tay hoặc hình ảnh.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "width": {"type": "number"},
                    "height": {"type": "number"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_element",
            "description": "Cập nhật nội dung, vị trí hoặc màu sắc của một phần tử trên bảng.",
            "parameters": {
                "type": "object",
                "properties": {
                    "elementId": {"type": "string"},
                    "content": {"type": "string"},
                    "mathSource": {"type": "string"},
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                },
                "required": ["elementId"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_element",
            "description": "Xóa một phần tử khỏi bảng trắng theo elementId.",
            "parameters": {
                "type": "object",
                "properties": {"elementId": {"type": "string"}},
                "required": ["elementId"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_lecture",
            "description": "Tạo bài giảng Lecture Script mới ở sidebar phải cho phiên học hiện tại.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "subject": {"type": "string"},
                    "summary": {"type": "string"},
                },
                "required": ["title"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_lecture_step",
            "description": "Thêm một bước giảng (Teaching Step) vào Lecture Script hiện tại.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lectureId": {"type": "string"},
                    "title": {"type": "string"},
                    "narration": {"type": "string", "description": "Nội dung Markdown + KaTeX ($...$, $$...$$)"},
                    "formulas": {"type": "array", "items": {"type": "string"}},
                    "elementIds": {"type": "array", "items": {"type": "string"}},
                    "simulationActions": {
                        "type": "array",
                        "description": "Các nút thử nghiệm. target là ID của mô phỏng đã chèn.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "label": {"type": "string"},
                                "target": {"type": "string"},
                                "params": {"type": "object"},
                            },
                            "required": ["label", "target", "params"],
                        },
                    },
                    "thinkingQuestion": {"type": "string"},
                },
                "required": ["lectureId", "title", "narration"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_skills",
            "description": "Liệt kê các skill sư phạm/chuyên môn có sẵn trong workspace để chọn đọc khi cần.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_skill",
            "description": "Đọc hướng dẫn chi tiết (SKILL.md) của một skill cụ thể trước khi thực hiện tác vụ chuyên biệt.",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Tên skill lấy từ list_skills (ví dụ: live-teacher, math-solver)."},
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "answer_question",
            "description": "Đóng một câu hỏi đang chờ trong hàng đợi Ask AI.",
            "parameters": {
                "type": "object",
                "properties": {
                    "questionId": {"type": "string"},
                    "response": {"type": "string"},
                },
                "required": ["questionId", "response"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_selection",
            "description": "Đọc vùng chọn hiện tại của học sinh, các phần tử bên trong và vị trí trống gợi ý bên cạnh.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_pending_questions",
            "description": "Liệt kê các câu hỏi đang chờ trong hàng đợi Ask AI.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_arrow",
            "description": "Vẽ mũi tên liên kết giữa hai điểm (x1, y1) -> (x2, y2) trên bảng trắng.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x1": {"type": "number"},
                    "y1": {"type": "number"},
                    "x2": {"type": "number"},
                    "y2": {"type": "number"},
                    "strokeColor": {"type": "string"},
                    "strokeWidth": {"type": "number"},
                },
                "required": ["x1", "y1", "x2", "y2"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_shape",
            "description": "Vẽ hình cơ bản (rect, circle, ellipse) lên bảng trắng.",
            "parameters": {
                "type": "object",
                "properties": {
                    "shapeType": {"type": "string", "enum": ["rect", "circle", "ellipse"]},
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "width": {"type": "number"},
                    "height": {"type": "number"},
                    "content": {"type": "string"},
                    "strokeColor": {"type": "string"},
                    "fillColor": {"type": "string"},
                },
                "required": ["shapeType"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "highlight_region",
            "description": "Tạo khung tô sáng màu cam quanh vùng cần nhấn mạnh hoặc lỗi sai.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "width": {"type": "number"},
                    "height": {"type": "number"},
                },
                "required": ["x", "y", "width", "height"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "focus_region",
            "description": "Di chuyển camera/viewport của học sinh tập trung vào vùng (x, y, width, height).",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "width": {"type": "number"},
                    "height": {"type": "number"},
                },
                "required": ["x", "y", "width", "height"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "move_pointer",
            "description": "Di chuyển con trỏ giáo viên (TeacherPointer) tới tọa độ (x, y) để chỉ trực tiếp trên bảng.",
            "parameters": {
                "type": "object",
                "properties": {
                    "x": {"type": "number"},
                    "y": {"type": "number"},
                    "label": {"type": "string"},
                    "visible": {"type": "boolean"},
                },
                "required": ["x", "y"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "undo_agent_action",
            "description": "Hoàn tác thao tác gần nhất do AI thực hiện trên trang bảng hiện tại.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_lecture_state",
            "description": "Đọc bài giảng Lecture Script đang mở và danh sách bước giảng trên trang hiện tại.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_lecture_explanation",
            "description": "Bổ sung giải thích theo cấp độ vào một bước giảng (stepId) đã có trong Lecture Script.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lectureId": {"type": "string"},
                    "stepId": {"type": "string"},
                    "content": {"type": "string"},
                    "level": {
                        "type": "string",
                        "enum": ["intuition", "basic", "detailed", "proof", "application", "advanced"],
                    },
                    "title": {"type": "string"},
                },
                "required": ["lectureId", "stepId", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "link_lecture_elements",
            "description": "Gắn danh sách elementIds vào một bước giảng để đồng bộ bảng và sidebar.",
            "parameters": {
                "type": "object",
                "properties": {
                    "lectureId": {"type": "string"},
                    "stepId": {"type": "string"},
                    "elementIds": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["lectureId", "stepId", "elementIds"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_pages",
            "description": "Liệt kê các trang bảng trắng trong phiên học hiện tại.",
            "parameters": {"type": "object", "properties": {}, "required": []},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_page",
            "description": "Tạo trang bảng trắng mới và tùy chọn chuyển sang trang đó.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "background": {"type": "string", "enum": ["grid", "lined", "dots", "blank"]},
                    "activate": {"type": "boolean"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_get",
            "description": "Đọc các tệp bộ nhớ học tập trong thư mục memory/ (hoặc một tệp cụ thể).",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "memory_update",
            "description": "Cập nhật nội dung một tệp bộ nhớ học tập hợp lệ trong thư mục memory/.",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["filename", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_exercise",
            "description": "Tạo một bài tập thực hành có phân tầng Bloom và đưa thẳng vào tab Luyện tập của buổi học (hỗ trợ tự động chấm bằng SymPy qua expectedSolution hoặc verifyCode).",
            "parameters": {
                "type": "object",
                "properties": {
                    "promptMd": {"type": "string", "description": "Đề bài (hỗ trợ Markdown & LaTeX $...$)."},
                    "topic": {"type": "string"},
                    "bloomLevel": {"type": "string", "enum": ["remember", "understand", "apply", "analyze", "create"]},
                    "hints": {"type": "array", "items": {"type": "string"}},
                    "expectedSolution": {"type": "string", "description": "Biểu thức đáp án chuẩn (dạng SymPy như '2*x + 3' hoặc số) để chấm tự động."},
                    "verifyCode": {"type": "string", "description": "Đoạn mã Python tùy chọn dùng biến `student_answer` và gán `result = True/False`."},
                },
                "required": ["promptMd"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_mastery",
            "description": "Cập nhật mức độ thành thạo (0-5) cho một chủ đề trong cơ sở dữ liệu học tập và đồng bộ sang memory/. Chỉ tăng mức >= 3 khi có bằng chứng học sinh tự làm đúng.",
            "parameters": {
                "type": "object",
                "properties": {
                    "subject": {"type": "string"},
                    "topic": {"type": "string"},
                    "level": {"type": "integer", "minimum": 0, "maximum": 5},
                    "evidence": {"type": "string"},
                },
                "required": ["topic", "level"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_documents",
            "description": "Liệt kê các tài liệu PDF sách giáo khoa hoặc tệp đã nhập vào buổi học hiện tại.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_documents",
            "description": "Tìm kiếm nội dung văn bản trong tất cả các trang của PDF sách giáo khoa đã nhập vào buổi học.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Từ khóa hoặc cụm từ cần tra trong sách giáo khoa."},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_student",
            "description": "Pause teaching and ask the student a guiding question on the board before continuing to the next step.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "Short question for the student to answer or solve on the board."},
                    "hint": {"type": "string", "description": "Optional brief hint if the student gets stuck."},
                    "focusElementIds": {"type": "array", "items": {"type": "string"}, "description": "Optional board element IDs the student should look at."},
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_student",
            "description": "Pause teaching and ask the student a guiding question on the board before continuing to the next step.",
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {"type": "string", "description": "Short question for the student to answer or solve on the board."},
                    "hint": {"type": "string", "description": "Optional brief hint if the student gets stuck."},
                    "focusElementIds": {"type": "array", "items": {"type": "string"}, "description": "Optional board element IDs the student should look at."},
                },
                "required": ["question"],
            },
        },
    },
]
