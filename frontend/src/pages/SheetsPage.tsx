import { useRef, useState } from 'react'
import { api, type ResultRow, type SheetSummary } from '../api/client'
import { keyName, parseKeyFile } from '../answerKey'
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

const number = (value: number) => value.toLocaleString('vi-VN', { maximumFractionDigits: 2 })

/** Lưu file đáp án rồi gán cho các phiếu. Trả về thông báo cho người dùng. */
async function applyKey(file: File, sheets: SheetSummary[]): Promise<string> {
  const key = parseKeyFile(await file.text())
  const count = Object.keys(key).length
  // không gán nhầm đáp án 50 câu cho phiếu 35 câu
  const fitting = sheets.filter((s) => s.total_questions === count)
  if (fitting.length === 0) {
    throw new Error(`Đáp án có ${count} câu, không phiếu nào đang chọn có đúng ${count} câu`)
  }
  const code = keyName(file.name)
  await api.putKey(code, key)
  for (const sheet of fitting) await api.patchSheet(sheet.id, { exam_code: code })
  const skipped = sheets.length - fitting.length
  return (
    `Đã chấm ${fitting.length} phiếu theo đáp án ${code}` +
    (skipped > 0 ? `, bỏ qua ${skipped} phiếu khác số câu` : '')
  )
}

function KeyUpload({ label, onFile }: { label: string; onFile: (file: File) => void }) {
  return (
    <label className="button">
      {label}
      <input
        type="file"
        accept=".txt,.csv"
        hidden
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = '' // để chọn lại đúng file đó vẫn chạy
          if (file) onFile(file)
        }}
      />
    </label>
  )
}

function ScoreCell({ result }: { result?: ResultRow }) {
  if (!result || result.score === null || result.max_score === null) return <>-</>
  return (
    <div className="nowrap">
      <strong>
        {number(result.score)} / {number(result.max_score)}
      </strong>
      <div className="muted">
        đúng {result.correct}/{result.total}
        {result.status === 'provisional' && ' (tạm tính)'}
      </div>
    </div>
  )
}

export function SheetsPage() {
  const { data: sheets, error, reload } = useFetch(api.listSheets, 2000)
  const results = useFetch(api.listResults, 2000)
  const [openId, setOpenId] = useState<string>()
  const [message, setMessage] = useState<{ ok: boolean; text: string }>()

  async function grade(file: File, targets: SheetSummary[]) {
    try {
      setMessage({ ok: true, text: await applyKey(file, targets) })
    } catch (e) {
      setMessage({ ok: false, text: messageOf(e) })
    }
    reload()
    results.reload()
  }

  const done = sheets?.filter((s) => s.status === 'done') ?? []

  if (openId) return <SheetView id={openId} onBack={() => setOpenId(undefined)} />

  return (
    <>
      <UploadForm onUploaded={reload} />
      {error && <p className="error">{error}</p>}
      {sheets?.length === 0 && <p>Chưa có phiếu nào. Chọn ảnh ở trên để bắt đầu.</p>}
      {message && <p className={message.ok ? 'ok' : 'error'}>{message.text}</p>}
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
              <th>
                Đáp án
                <br />
                <KeyUpload
                  label="Tải cho tất cả"
                  onFile={(f) => void grade(f, done.filter((s) => !s.exam_code))}
                />
              </th>
              <th>Điểm</th>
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
                <td>
                  {s.status === 'done' ? (
                    <KeyUpload
                      label={s.exam_code ? 'Đổi' : 'Tải lên'}
                      onFile={(f) => void grade(f, [s])}
                    />
                  ) : (
                    '-'
                  )}
                </td>
                <td>
                  <ScoreCell result={results.data?.find((r) => r.sheet_id === s.id)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
