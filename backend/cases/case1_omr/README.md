# Case 1: phiếu tô tròn (OMR)

Người làm: **A**. Chỉ sửa trong thư mục này, không import code của case khác.

Hiện `processor.py` là stub: trả dữ liệu giả và ảnh crop giả.

## Input

`process(images, template, out_dir) -> SheetResult` trong `processor.py`:

- `images`: đường dẫn ảnh các trang của **một** phiếu, đúng thứ tự. Phiếu có thể có vết tẩy chì.
- `template`: nội dung `templates/default.json`, hoặc `None` nếu không có file đó. Định dạng do bạn tự quyết, file hiện có chỉ là ví dụ.
- `out_dir`: thư mục đã tạo sẵn để ghi ảnh crop. Tên thư mục chính là `sheet_id`.

Đường dẫn có thể có dấu tiếng Việt. `cv2.imread` và `cv2.imwrite` hỏng với đường dẫn như vậy trên Windows, nên dùng `read_image` và cách ghi file có sẵn trong stub.

## Output

`SheetResult` theo `backend/core/schemas/schema.py`. Ngoài schema, cần giữ thêm:

- `sheet_id = Path(out_dir).name`.
- `crop_path` tính từ `out_dir` (ví dụ `P1.01.png`), file `.png` hoặc `.jpg`. Câu `review` bắt buộc có ảnh crop.
- Câu `review`: `answer` là đáp án máy gợi ý, không đoán được thì để `None`.
- Phiếu không xử lý được (ảnh hỏng, không thấy khung): trả `error` là một câu dễ hiểu và `answers=[]`. Câu này hiện thẳng trên web nên đừng ghi đường dẫn file vào.

## Việc cần làm

1. `preprocess/`: tìm 4 mã ArUco, nắn ảnh bằng homography, cắt từng ô tròn theo template.
2. `inference/`: chấm mức tô bằng đặc trưng OpenCV. Ca mập mờ (tẩy chưa sạch, tô mờ) đưa qua MobileNetV3-Small chạy ONNX Runtime.
3. Chọn ngưỡng `auto` / `review` / `blank`, đo bằng `make eval N=1`.
4. `training/`: script train và xuất ONNX. Thư viện train ghi ở file riêng trong thư mục này.

Nạp model ở mức module (trong `inference/`). Service chỉ import một lần nên model nằm luôn trong RAM. Mỗi lúc chỉ có một phiếu chạy, không cần lo nhiều luồng.

## Chạy và test riêng case này

Chạy từ gốc repo, chỉ cần Python 3.11. Không cần bật case khác, backend hay Node.

```
make setup-case N=1     # tạo .venv riêng, chạy lại khi đổi requirements.txt
make test-case N=1      # tests/ của case này và test hợp đồng chung
make run-case N=1       # service ở http://127.0.0.1:8001/docs, sửa code xong phải chạy lại
make eval N=1           # đo với nhãn trong data/labels/
```

Muốn thử trên web: mở thêm hai terminal chạy `make run-backend` và `make run-frontend` (cần `make setup-backend` và `make setup-frontend` trước).

Nhãn cho `make eval` là mỗi phiếu một file `data/labels/<tên>.json`, đường dẫn ảnh tính từ file JSON, `null` là bỏ trống:

```json
{"images": ["../images/001.jpg"], "answers": {"P1.01": "A", "P1.02": null}}
```

`data/` và weights không được commit.
