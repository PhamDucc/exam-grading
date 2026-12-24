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

## Đã làm: nắn ảnh và chấm bằng OpenCV

`preprocess/align.py` thử lần lượt, phương án nào qua bước kiểm tra lưới ô tròn thì dùng:

1. Ô vuông đen ở góc: khớp được 4, 3 hoặc 2 ô trong số template khai báo.
2. Ảnh phiếu trắng mẫu (`reference` trong template).
3. Mép tờ giấy trên nền tối.
4. Cả khung ảnh là tờ phiếu (scan, ảnh chụp màn hình).

## Template và tự nhận mẫu

Mỗi file `templates/*.json` mô tả một mẫu phiếu: cỡ ảnh chuẩn, vị trí ô vuông góc, toạ độ các ô tròn.
Máy cần nó để biết ô nào thuộc câu nào. Không phải đổi file: `preprocess/identify.py` tự chọn mẫu.
`default.json` là phiếu 35 câu.

Có sẵn: 35, 50 (ngoại ngữ), 60 (A-E), và `mau_20/40/60/80/100/120/150` (ảnh để in trong `sheets/`).
Câu 100 trở đi đánh số `P2.00`, `P2.01`... vì schema chỉ cho 2 chữ số (đáp án trên web cũng ghi vậy).

Thêm mẫu (chạy trong `backend/`, bằng Python của `.venv` case 1):

```
python -m cases.case1_omr.tools.make_sheet 90                      # phiếu mới để in
python -m cases.case1_omr.tools.from_image trang.png ten --top 0.3  # phiếu có sẵn, từ ảnh trắng
```

### Phiếu Bộ GD 2025 (CV 1239): `templates/bgd2025.json`

40 câu ABCD, 8 câu Đúng/Sai (mỗi câu 4 ý), số báo danh 8 số, mã đề 4 số. Ảnh mẫu `bgd2025.png` là phiếu
trắng cắt từ ảnh chụp màn hình, phóng 2 lần. Phần III (trả lời ngắn) chưa có vì ảnh mẫu bị cắt trước phần đó.

- Câu Đúng/Sai: mỗi khối `{"type": "true_false", "number": 1, "x": [tâm Đúng, tâm Sai], "y0", "dy", "items": 4}`
  là MỘT câu; hàng 1 đến 4 ứng với `.a` đến `.d` dù phiếu in a) b) c) d) hay 1) 2) 3) 4).
  Mã câu `P2.01.a`... (`"part"` mặc định 2), đáp án `D` (Đúng) hoặc `S` (Sai). Tô cả hai ô hoặc tô mờ thì `review`.
- Số báo danh, mã đề: `"fields": {"student_id": {...}, "exam_code": {...}}` trong từng page, mỗi trường là các
  cột chữ số `{"x": [tâm từng cột], "y0", "dy"}`, hàng 1 đến 10 là chữ số 0 đến 9. Kết quả vào `student_id`, `exam_code`
  của `SheetResult` (chuỗi chữ số, giữ số 0 đầu như `0135`). Cột trống ở đầu hoặc cuối bị bỏ nên `--123456` ra
  `123456`. **Không chắc thì trả `None`** (không tô, tô đôi, tô mờ, cột trống nằm giữa) để người dùng nhập tay.
  Ô chữ số cũng được dùng làm điểm neo khi nắn ảnh và không bị tính là "ô lạ".
- `bubble_radius` là bán kính **đường tròn nét vẽ** (tâm nét), không phải mép ngoài. Phiếu này nét dày và mờ nên
  mép ngoài ~15 nhưng tâm nét ~13; đặt 15 thì bước khớp vòng tròn trượt vài pixel và không nắn được.
  Với mẫu mới: `bubble_radius` quá lớn sẽ làm nắn ảnh thất bại, thử giảm 1 đến 2.

Giới hạn:

- Không có ô vuông và không có ảnh mẫu: dựa vào số câu in bên trái mỗi hàng để biết chiều phiếu, nên chụp thẳng chiều.
- Schema chung chỉ nhận A-D: câu tô E được đưa `review` với `answer = null`.

## Việc còn lại

1. Ca mập mờ (tẩy chưa sạch, tô mờ): MobileNetV3-Small chạy ONNX Runtime, script train trong `training/`.
2. Chỉnh ngưỡng `auto` / `review` / `blank` bằng `make eval N=1` trên ảnh chụp thật.
3. Phần III (trả lời ngắn) của phiếu Bộ GD, cần ảnh phiếu đầy đủ để dựng template.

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

## Mẫu dựng từ ảnh chụp (`reading: "photo"`)

`toeic200` và `bgd_ovuong` (đủ 3 phần, có câu điền số `type: "short"`) dựng từ một ảnh chụp mỗi mẫu,
vùng tên đã xoá trắng. `points` là toạ độ riêng từng ô vì giấy cong; `align: "reference"` nắn theo ảnh
mẫu rồi giữ nguyên toạ độ. Chấm bằng độ đậm tương đối giữa các ô cùng hàng, trên kênh đỏ để bỏ qua bút
đỏ của người chấm (xem cuối `inference/features.py`). Ngưỡng mới đo trên 2 ảnh đó, cần đo lại khi có
thêm phiếu thật. `bgd_ovuong` chưa đọc số báo danh, mã đề.

Câu Đúng/Sai khai báo được theo hai cách: `number` (một khối một câu) hoặc `first` + `count` (nhiều câu
trong một khối, mỗi câu `items` hàng).

Phiếu không khớp mẫu nào: `preprocess/guess.py` tự dò lưới ô tròn (Hough + lần theo cột), đoán khối
A-D(E), Đúng/Sai (4 hàng 2 ô, hoặc 4 ô có kẻ dọc giữa), điền số (lưới 0-9 có hàng dấu phẩy phía trên),
bỏ qua số báo danh / mã đề, rồi đánh số theo dải ngang từ trên xuống, hết cột này sang cột khác.
Không đọc được số câu in trên phiếu nên mọi câu đoán ra đều là `review`. Đã thử trên 2 ảnh chụp thật:
ảnh sạch đúng 200/200 và 77/78, ảnh bị xoay, nghiêng, tối, mờ sai 0-5 câu (đều ở diện duyệt).
