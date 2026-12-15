import { AnswerPicker, answerLabel } from '../AnswerPicker'
import { api, cropUrl } from '../api/client'
import { useFetch } from '../useFetch'

// Thẻ vừa duyệt biến mất và thẻ sau dồn lên. Chờ một chút để bấm đúp không trúng thẻ sau.
const AFTER_SAVE_MS = 400

export function ReviewsPage() {
  const { data: reviews, error, reload } = useFetch(api.listReviews, 5000)

  async function afterSave() {
    await new Promise((resolve) => setTimeout(resolve, AFTER_SAVE_MS))
    await reload()
  }

  return (
    <>
      {error && <p className="error">{error}</p>}
      {reviews?.length === 0 && <p>Không còn câu nào cần duyệt.</p>}
      {reviews && reviews.length > 0 && (
        <p>
          Còn <b>{reviews.length}</b> câu. Bấm vào đáp án đúng là lưu ngay, viền đậm là máy gợi ý.
        </p>
      )}
      <div className="cards">
        {reviews?.map((r) => (
          <article key={`${r.sheet_id}/${r.question_id}`} className="panel card">
            <header>
              <b>{r.question_id}</b>{' '}
              <span className="muted">
                Case {r.case}, {r.filename}
                {r.student_id && `, SBD ${r.student_id}`}, trang {r.page}
              </span>
            </header>
            {r.has_crop ? (
              <img src={cropUrl(r.sheet_id, r.question_id)} alt={`Ảnh câu ${r.question_id}`} />
            ) : (
              <p className="muted">Không có ảnh crop</p>
            )}
            <p className="muted">
              Máy gợi ý: {answerLabel(r.type, r.machine_answer)} ({Math.round(r.confidence * 100)}%)
            </p>
            <AnswerPicker sheetId={r.sheet_id} item={r} onSaved={afterSave} />
          </article>
        ))}
      </div>
    </>
  )
}
