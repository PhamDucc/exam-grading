import { useRef, useState } from 'react'
import { api, type SheetSummary } from '../api/client'
import { messageOf, useFetch } from '../useFetch'
import { SheetView } from './SheetView'

const CASES = [
  [1, 'Case 1: phiếu tô tròn'],
  [2, 'Case 2: khoanh trên đề'],
  [3, 'Case 3: phiếu kẻ bảng'],
] as const

const STATUS: Record<SheetSummary['status'], string> = {
  queued: 'Đang chờ',
  processing: 'Đang xử lý',
  done: 'Xong',
  error: 'Lỗi',
}

function UploadForm({ onUploaded }: { onUploaded: () => void }) {
  const [caseNumber, setCaseNumber] = useState(1)
  const [onePerSheet, setOnePerSheet] = useState(true)
  const [files, setFiles] = useState<File[]>([])
  const [busy, setBusy] = useState(false)
  const [errors, setErrors] = useState<string[]>([])
  const input = useRef<HTMLInputElement>(null)

  async function upload() {
    setBusy(true)
    const failed: string[] = []
    for (const pages of onePerSheet ? files.map((f) => [f]) : [files]) {
      try {
        await api.uploadSheet(pages, caseNumber)
      } catch (e) {
        failed.push(messageOf(e))
      }
      onUploaded()
    }
    setErrors(failed)
    setFiles([])
    if (input.current) input.current.value = ''
    setBusy(false)
  }

  return (
    <form
      className="panel"
      onSubmit={(e) => {
        e.preventDefault()
        void upload()
      }}
    >
      <label>
        Loại phiếu{' '}
        <select value={caseNumber} onChange={(e) => setCaseNumber(Number(e.target.value))}>
          {CASES.map(([n, label]) => (
            <option key={n} value={n}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <label>
        Ảnh{' '}
        <input
          ref={input}
          type="file"
          accept="image/*"
          multiple
          onChange={(e) => setFiles([...(e.target.files ?? [])])}
        />
      </label>
      {files.length > 1 && (
        <label>
          <input
            type="checkbox"
            checked={!onePerSheet}
            onChange={(e) => setOnePerSheet(!e.target.checked)}
          />{' '}
          {files.length} ảnh này là các trang của cùng một phiếu
        </label>
      )}
      <button className="primary" disabled={busy || files.length === 0}>
        {busy ? 'Đang tải lên...' : 'Tải lên'}
      </button>
      {errors.map((e, i) => (
        <p key={i} className="error">
          {e}
        </p>
      ))}
    </form>
  )
}

export function SheetsPage() {
  const { data: sheets, error, reload } = useFetch(api.listSheets, 2000)
  const [openId, setOpenId] = useState<string>()

  if (openId) return <SheetView id={openId} onBack={() => setOpenId(undefined)} />

  return (
    <>
      <UploadForm onUploaded={reload} />
      {error && <p className="error">{error}</p>}
      {sheets?.length === 0 && <p>Chưa có phiếu nào. Chọn ảnh ở trên để bắt đầu.</p>}
      {sheets && sheets.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Phiếu</th>
              <th>Case</th>
              <th>Trạng thái</th>
              <th>Số báo danh</th>
              <th>Mã đề</th>
              <th>Cần duyệt</th>
            </tr>
          </thead>
          <tbody>
            {sheets.map((s) => (
              <tr key={s.id}>
                <td>
                  <button className="link" onClick={() => setOpenId(s.id)}>
                    {s.filename}
                  </button>
                </td>
                <td>{s.case}</td>
                <td>
                  <span className={`badge ${s.status}`}>{STATUS[s.status]}</span> {s.error}
                </td>
                <td>{s.student_id ?? '-'}</td>
                <td>{s.exam_code ?? '-'}</td>
                <td>{s.status === 'done' ? `${s.pending_review}/${s.total_questions}` : '-'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
