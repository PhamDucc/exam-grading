# Case 2: khoanh trên đề, gạch sửa, viết lại

Người làm: **B**. Chỉ sửa trong thư mục này, không import code của case khác.

## Trạng thái

- Xong: Rule Engine (`inference/rules.py`), `process()` nối Rule Engine và ngưỡng tin cậy, test và lint sạch.
- Còn là stub: `inference/reader.py` (trả dữ liệu giả về 4 ô và chữ viết lại), `write_crop()` (ảnh crop giả), `exam_code="201"` (gán cứng).

## Kiểu làm bài cần xử lý

Học sinh làm bài trực tiếp trên đề in sẵn, không có phiếu trả lời riêng:

1. Khoanh thẳng một phương án.
2. Khoanh một phương án, gạch đi, rồi khoanh phương án khác.
3. Khoanh một phương án, gạch đi, viết lại chữ cái (cùng chữ hoặc chữ khác) cạnh chỗ vừa gạch rồi khoanh vào chữ mới. **Chữ viết lại** trong code là chữ này.
4. Khoanh hai phương án trở lên mà không gạch cái nào. Máy không biết học sinh chọn cái nào nên chuyển `review`, `answer=None`.
5. Khoanh rồi gạch hết, không khoanh lại cái nào. Không rõ ý học sinh nên chuyển `review`, `answer=None`.
6. Bỏ trống.

Đề của mọi cấp có thể đi qua case này, nên số phương án, số câu mỗi trang và số cột không được viết cứng trong code. Khi cần thì đặt trong `templates/default.json`.

## Input

`process(images, template, out_dir) -> SheetResult` trong `processor.py`:

- `images`: đường dẫn ảnh các trang của **một** phiếu, đúng thứ tự. Một đề thường có nhiều trang.
- `template`: hiện là `None`. Nếu cần template, tạo `templates/default.json` là được nạp tự động.
- `out_dir`: thư mục đã tạo sẵn để ghi ảnh crop. Tên thư mục chính là `sheet_id`.

Đường dẫn có thể có dấu tiếng Việt. `cv2.imread` và `cv2.imwrite` hỏng với đường dẫn như vậy trên Windows, nên dùng `read_image` và cách ghi file có sẵn trong `processor.py`.

## Output

`SheetResult` theo `backend/core/schemas/schema.py`. Ngoài schema, cần giữ thêm:

- `sheet_id = Path(out_dir).name`.
- `crop_path` tính từ `out_dir` (ví dụ `P1.01.png`), file `.png` hoặc `.jpg`. Câu `review` bắt buộc có ảnh crop.
- Câu `review`: `answer` là đáp án máy gợi ý, không đoán được thì để `None`.
- Phiếu không xử lý được (ảnh hỏng, không thấy khung, chưa có model): trả `error` là một câu dễ hiểu và `answers=[]`. Câu này hiện thẳng trên web nên đừng ghi đường dẫn file vào.

## Cấu trúc code

```
processor.py          # process(): chỉ điều phối
inference/
  reader.py           # read_sheet(pages) -> list[QuestionRead]  (hiện là stub)
  rules.py            # decide(), settle(): chốt đáp án, thuần Python
tests/
  test_processor.py
  test_rules.py
```

`read_sheet()` trả mỗi câu một `QuestionRead`: `options` (4 ô A-D, mỗi ô có `state` là `Trong`, `Khoanh` hoặc `Bi_gach`), `rewritten` (chữ viết lại **đã khoanh**, chưa bị gạch) và `confidence`. Khi có model thật chỉ thay thân `read_sheet()`, `processor.py` không phải sửa.

## Rule Engine

`decide(options, rewritten) -> (answer, status, source)`:

| Tình huống | Kết quả |
|---|---|
| Khoanh đúng 1 ô, không có chữ viết lại | `auto`, nguồn `cnn` |
| Có đúng 1 chữ viết lại | `auto`, nguồn `rule`, chọn chữ viết lại |
| Khoanh nhiều ô, hoặc nhiều chữ viết lại | `review`, `answer=None` |
| Chỉ có ô bị gạch, không có gì khác | `review`, `answer=None` |
| Không có dấu nào | `blank` |
| Số ô khác 4 | `review`, `answer=None` |

Rule Engine không đoán thay học sinh: không chắc thì `review` và `answer=None`.

Ca "khoanh B, không gạch, rồi viết thêm C" nhóm coi là không xảy ra nên không xử lý riêng. Nếu xảy ra thì máy chọn chữ viết lại và đánh `auto`. Khi có ảnh thật mà thấy ca này xuất hiện thì cần thêm lại nhánh chuyển `review`.

`settle(status, confidence)` chuyển `auto` và `blank` sang `review` khi `confidence` dưới `AUTO_THRESHOLD`. Giá trị 0.8 hiện là số tạm, chưa đo, cần chọn lại bằng `make eval N=2`.

## Việc cần làm

1. `preprocess/`: nắn ảnh trang đề, chuẩn hóa ánh sáng, chia cột, cắt câu.
2. `inference/`: detector tìm ô phương án, vòng khoanh, nét gạch, chữ viết lại. Bộ phân loại (MobileNetV3-Small) cho trạng thái ô và chữ viết tay. Chạy bằng ONNX Runtime. Detector YOLO11n chờ nhóm quyết định (xem bên dưới).
3. Thay `reader.py` và `write_crop()` bằng bản dùng ảnh thật.
4. Chọn ngưỡng `auto` / `review` / `blank`, đo bằng `make eval N=2`.
5. `training/`: script train và xuất ONNX. **Chưa dùng `ultralytics`**: license AGPL, nhóm chưa quyết.

Stub trả `student_id=None` vì đề thi có thể không có chỗ tô số báo danh. Người duyệt nhập được trên web.

Nạp model ở mức module (trong `inference/`) và chịu được việc thiếu file weights (không commit weights): thiếu thì `process()` trả `error`, không để import bị lỗi. Service chỉ import một lần nên model nằm luôn trong RAM. Mỗi lúc chỉ có một phiếu chạy, không cần lo nhiều luồng.

## Việc còn mở

- Vụ `ultralytics` (AGPL) cần nhóm quyết định trước khi train detector.
- Test e2e (`tests/e2e`, thuộc phần nền tảng) đòi mỗi case trả ít nhất một câu `review` và `exam_code` trên một ảnh trắng. Khi thay dữ liệu giả bằng model thật, test này sẽ hỏng và cần nền tảng sửa.
- `exam_code` khi làm thật lấy từ đâu (đề có mã đề hay không) chưa chốt.
- Cấp học và loại ảnh (scan hay chụp điện thoại) chưa rõ, cần ảnh mẫu thật của từng cấp.

## Chạy và test riêng case này

Chạy từ gốc repo, chỉ cần Python 3.11. Không cần bật case khác, backend hay Node.

```
make setup-case N=2     # tạo .venv riêng, chạy lại khi đổi requirements.txt
make test-case N=2      # tests/ của case này và test hợp đồng chung
make run-case N=2       # service ở http://127.0.0.1:8002/docs, sửa code xong phải chạy lại
make eval N=2           # đo với nhãn trong data/labels/
```

Trước khi commit chạy `make format` rồi `make lint-backend` (cần `make setup-backend` một lần).
Muốn thử trên web: mở thêm hai terminal chạy `make run-backend` và `make run-frontend` (cần `make setup-backend` và `make setup-frontend` trước).

Nhãn cho `make eval` là mỗi phiếu một file `data/labels/<tên>.json`, đường dẫn ảnh tính từ file JSON, `null` là bỏ trống:

```json
{"images": ["../images/001.jpg"], "answers": {"P1.01": "A", "P1.02": null}}
```

`data/` và weights không được commit.