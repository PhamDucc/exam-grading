# Hệ thống chấm trắc nghiệm

Upload ảnh phiếu, máy đọc đáp án, câu khó đưa cho người duyệt bằng một cú bấm, rồi tính điểm và xuất CSV. Chạy trên CPU.

Hiện ba case là **stub trả dữ liệu giả**. Phần nền tảng (API, web, tính điểm, eval) đã chạy thật.

| Case | Loại phiếu | Thư mục | Người làm | Cổng |
|---|---|---|---|---|
| 1 | Phiếu tô tròn, có vết tẩy chì | [backend/cases/case1_omr](backend/cases/case1_omr) | A | 8001 |
| 2 | Khoanh trên đề, gạch sửa, viết lại | [backend/cases/case2_paper](backend/cases/case2_paper) | B | 8002 |
| 3 | Phiếu kẻ bảng | [backend/cases/case3_table](backend/cases/case3_table) | C | 8003 |

## Cài và chạy

Cần có Python 3.11, Node.js 22 (từ 22.13), GNU Make. Trên Windows: `winget install ezwinports.make`, rồi mở terminal mới.

```
make setup     # tạo 4 virtualenv và cài frontend
make test
make run       # mở http://127.0.0.1:5173, dừng bằng Ctrl+C
```

Chỉ làm một case thì đọc README trong thư mục case đó: chỉ cần `make setup-case N=1` và `make test-case N=1`, không cần Node.

| Lệnh | Việc |
|---|---|
| `make run-case N=1` | chạy riêng service của một case |
| `make run-backend`, `make run-frontend` | chạy riêng API hoặc web |
| `make test-case N=1` | test riêng và test hợp đồng của một case, trong venv của case đó |
| `make test-platform`, `make test-e2e` | test nền tảng, test end-to-end với cả ba service thật |
| `make eval N=1` | đo một case với nhãn trong `data/labels/` |
| `make lint`, `make format` | kiểm tra, tự sửa định dạng |
| `make gen-api` | sinh lại kiểu TypeScript sau khi đổi API |

Không có `make` thì gọi thẳng: `py -3.11 scripts/dev.py run`, `py -3.11 scripts/dev.py test-case 1`.

Các biến môi trường: `BACKEND_PORT` (8010), `FRONTEND_PORT` (5173), `CASE1_PORT` đến `CASE3_PORT`, `EXAM_STORAGE` (nơi lưu ảnh và DB, mặc định `backend/storage`), `PROCESS_TIMEOUT` (120 giây mỗi phiếu).

## Các phần nối với nhau thế nào

```
trình duyệt -> Vite :5173 -> /api -> backend :8010 -> HTTP -> case 1 :8001
                                        |                  -> case 2 :8002
                                  SQLite + ảnh             -> case 3 :8003
```

- Mỗi case là một service có virtualenv riêng, do `backend/core/worker.py` bọc lại. Một case tắt hoặc lỗi thì phiếu của case đó báo lỗi, hai case kia vẫn chạy.
- Backend gửi cho case đường dẫn ảnh và `out_dir`, nên backend và các case phải chạy **cùng một máy**.
- Kết quả máy và đáp án người sửa nằm ở hai bảng riêng. Sửa tay không làm mất kết quả máy.
- Schema chung của ba case: [backend/core/schemas/schema.py](backend/core/schemas/schema.py).

## Đáp án và điểm

Trên web, mỗi dòng một câu: `P1.01 A 0,25`. Qua API:

```
PUT /api/answer-keys/101
{"P1.01": {"answer": "A", "points": 0.25}, "P2.01.a": {"answer": "D", "points": 0.25}}
```

- Điểm là tổng điểm các câu đúng. Câu Đúng/Sai tính riêng từng ý a, b, c, d.
- Trả lời ngắn so theo giá trị số: `1,50` bằng `1,5`.
- Còn câu chưa duyệt thì điểm là **tạm tính**, dùng tạm đáp án máy gợi ý.
- Câu có trong đáp án mà phiếu không có thì tính sai. Câu ngoài đáp án không có điểm.

API đầy đủ: chạy backend rồi mở http://127.0.0.1:8010/docs.

Ranh giới sở hữu và quy ước sửa code: [CLAUDE.md](CLAUDE.md).
