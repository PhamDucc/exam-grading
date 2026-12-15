# Quy ước repo

Hệ thống chấm trắc nghiệm, ba người làm ba case song song. Cách cài và chạy: README.md.

## Ranh giới sở hữu

| Đường dẫn | Chủ |
|---|---|
| `backend/cases/case1_omr/` | A |
| `backend/cases/case2_paper/` | B |
| `backend/cases/case3_table/` | C |
| Còn lại (`backend/core`, `api`, `eval`, `tests`, `frontend`, `scripts`, cấu hình gốc) | nền tảng, sửa qua PR có người duyệt |

- Đang làm một case thì chỉ sửa trong thư mục của case đó.
- Không import code của case khác, kể cả tiện ích ArUco hay ONNX. Thà chép lại còn hơn dùng chung.
- Case chỉ được import từ `core.schemas`. `tests/contract` kiểm tra điều này.
- `api`, `core`, `eval` không import `cases`. API chỉ gọi case qua HTTP.
- `backend/core/schemas/schema.py` là hợp đồng chung, sửa phải cả nhóm đồng ý.

## Frontend và backend

- Frontend chỉ hiển thị và gửi thao tác. Không tính điểm, không biết đường dẫn file trên server.
- Backend không render HTML. Response không được chứa đường dẫn file, ảnh crop lấy qua API.
- Đổi API thì chạy `make gen-api` và commit cả `frontend/openapi.json` lẫn `frontend/src/api/schema.d.ts`. Không sửa tay hai file này.
- Không ghi đè kết quả máy bằng đáp án người sửa.

## Khác

- Python 3.11, Node 22, phiên bản ghim bằng `==`. Suy luận chạy CPU bằng ONNX Runtime.
- Giữ OpenCV ở nhánh 4.x: bản 5.1 không còn `cv2.HOGDescriptor` trong gói chính.
- Chưa thêm `ultralytics` (license AGPL, nhóm chưa quyết).
- Không commit dataset, weights, ảnh phiếu thật của học sinh.
- Trước khi mở PR: `make test` và `make lint`. Chỉ sửa một case thì `make test-case N=` là đủ để chạy ở máy, CI chạy phần còn lại.
