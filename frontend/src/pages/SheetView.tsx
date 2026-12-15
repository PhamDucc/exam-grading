import { useCallback, useState } from 'react'
import { AnswerPicker, answerLabel } from '../AnswerPicker'
import { api, cropUrl, type AnswerOut, type SheetDetail } from '../api/client'
import { messageOf, useFetch } from '../useFetch'

const MACHINE_STATUS: Record<AnswerOut['machine_status'], string> = {
  auto: 'tự chốt',
  review: 'cần duyệt',
  blank: 'bỏ trống',
}

function InfoForm({ sheet, onSaved }: { sheet: SheetDetail; onSaved: () => void }) {
  const [studentId, setStudentId] = useState(sheet.student_id ?? '')
  const [examCode, setExamCode] = useState(sheet.exam_code ?? '')
  const [message, setMessage] = useState<{ ok: boolean; text: string }>()

  async function save() {
    try {
      // Chỉ gửi ô đã đổi, để không biến giá trị máy đọc thành giá trị người sửa
      await api.patchSheet(sheet.id, {
        ...(studentId !== (sheet.student_id ?? '') && { student_id: studentId || null }),
        ...(examCode !== (sheet.exam_code ?? '') && { exam_code: examCode || null }),
      })
      setMessage({ ok: true, text: 'Đã lưu' })
      onSaved()
    } catch (e) {
      setMessage({ ok: false, text: messageOf(e) })
    }
  }

  return (
    <form
      className="panel"
      onSubmit={(e) => {
        e.preventDefault()
        void save()
      }}
    >
      <label>
        Số báo danh{' '}
        <input value={studentId} onChange={(e) => setStudentId(e.target.value)} size={12} />
      </label>
      <label>
        Mã đề <input value={examCode} onChange={(e) => setExamCode(e.target.value)} size={8} />
      </label>
      <button>Lưu</button>
      <span className="muted">
        Máy đọc: {sheet.machine_student_id ?? 'không có'} / {sheet.machine_exam_code ?? 'không có'}
      </span>
      {message && <span className={message.ok ? 'ok' : 'error'}>{message.text}</span>}
    </form>
  )
}

export function SheetView({ id, onBack }: { id: string; onBack: () => void }) {
  const load = useCallback(() => api.getSheet(id), [id])
  const { data: sheet, error, reload } = useFetch(load)

  return (
    <>
      <button onClick={onBack}>← Danh sách phiếu</button>
      {error && <p className="error">{error}</p>}
      {sheet && (
        <>
          <h2>
            {sheet.filename} <span className="muted">Case {sheet.case}</span>
          </h2>
          {sheet.error && <p className="error">{sheet.error}</p>}
          {(sheet.status === 'queued' || sheet.status === 'processing') && (
            <p>
              Phiếu chưa xử lý xong. <button onClick={reload}>Tải lại</button>
            </p>
          )}
          {sheet.status === 'done' && (
            <>
              <InfoForm sheet={sheet} onSaved={reload} />
              <table>
                <thead>
                  <tr>
                    <th>Câu</th>
                    <th>Ảnh</th>
                    <th>Máy đọc</th>
                    <th>Đáp án cuối</th>
                    <th>Sửa</th>
                  </tr>
                </thead>
                <tbody>
                  {sheet.answers.map((a) => (
                    <tr key={a.question_id} className={a.needs_review ? 'pending' : ''}>
                      <td>{a.question_id}</td>
                      <td>
                        {a.has_crop && (
                          <img
                            className="thumb"
                            src={cropUrl(sheet.id, a.question_id)}
                            alt={`Ảnh ${a.question_id}`}
                          />
                        )}
                      </td>
                      <td>
                        {answerLabel(a.type, a.machine_answer)}{' '}
                        <span className="muted">
                          {MACHINE_STATUS[a.machine_status]}, {Math.round(a.confidence * 100)}%
                        </span>
                      </td>
                      <td>
                        <b>{answerLabel(a.type, a.final_answer)}</b>
                        {a.human_reviewed && <span className="muted"> người duyệt</span>}
                      </td>
                      <td>
                        <AnswerPicker sheetId={sheet.id} item={a} onSaved={reload} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </>
      )}
    </>
  )
}
