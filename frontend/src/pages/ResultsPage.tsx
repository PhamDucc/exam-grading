import { api, RESULTS_CSV_URL, type ResultRow } from '../api/client'
import { useFetch } from '../useFetch'

const STATUS: Record<ResultRow['status'], string> = {
  final: 'Chính thức',
  provisional: 'Tạm tính',
  no_exam_code: 'Chưa có mã đề',
  no_key: 'Chưa có đáp án',
  error: 'Phiếu lỗi',
}

const number = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 4 })

export function ResultsPage() {
  const { data: rows, error } = useFetch(api.listResults, 5000)

  return (
    <>
      <p>
        <a className="button" href={RESULTS_CSV_URL} download>
          Xuất CSV
        </a>
      </p>
      {error && <p className="error">{error}</p>}
      {rows?.length === 0 && <p>Chưa có phiếu nào xử lý xong.</p>}
      {rows && rows.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Số báo danh</th>
              <th>Mã đề</th>
              <th>Phiếu</th>
              <th>Case</th>
              <th>Điểm</th>
              <th>Câu đúng</th>
              <th>Trạng thái</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.sheet_id}>
                <td>{r.student_id ?? '-'}</td>
                <td>{r.exam_code ?? '-'}</td>
                <td>{r.filename}</td>
                <td>{r.case}</td>
                <td>
                  {r.score !== null && r.max_score !== null
                    ? `${number(r.score)} / ${number(r.max_score)}`
                    : '-'}
                </td>
                <td>{r.correct !== null ? `${r.correct}/${r.total}` : '-'}</td>
                <td>
                  <span className={`badge ${r.status}`}>{STATUS[r.status]}</span>
                  {r.pending_review > 0 && ` còn ${r.pending_review} câu cần duyệt`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
