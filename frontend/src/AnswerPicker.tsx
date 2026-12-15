import { useState } from 'react'
import { api, type AnswerOut } from './api/client'
import { messageOf } from './useFetch'

const CHOICES = {
  abcd: [
    ['A', 'A'],
    ['B', 'B'],
    ['C', 'C'],
    ['D', 'D'],
  ],
  true_false: [
    ['D', 'Đúng'],
    ['S', 'Sai'],
  ],
} as const

export function answerLabel(type: AnswerOut['type'], answer: string | null): string {
  if (answer === null) return '(trống)'
  if (type === 'true_false') return answer === 'D' ? 'Đúng' : 'Sai'
  return answer
}

interface Props {
  sheetId: string
  item: AnswerOut
  onSaved: () => void | Promise<void>
}

/** Một cú bấm là lưu. Nút có viền đậm là đáp án đang dùng (máy gợi ý hoặc người đã chọn). */
export function AnswerPicker({ sheetId, item, onSaved }: Props) {
  const [text, setText] = useState(item.final_answer ?? '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string>()

  async function save(answer: string | null) {
    setSaving(true)
    setError(undefined)
    try {
      await api.saveAnswer(sheetId, item.question_id, answer)
      await onSaved()
    } catch (e) {
      setError(messageOf(e))
    } finally {
      setSaving(false)
    }
  }

  const blankIsCurrent = item.final_answer === null && !item.needs_review

  return (
    <div className="picker">
      {item.type === 'short' ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void save(text.trim().replace('.', ','))
          }}
        >
          <input
            aria-label={`Đáp án ${item.question_id}`}
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder="-1,5"
            size={8}
          />
          <button disabled={saving || !text.trim()}>Lưu</button>
        </form>
      ) : (
        CHOICES[item.type].map(([value, label]) => (
          <button
            key={value}
            className={item.final_answer === value ? 'current' : ''}
            disabled={saving}
            onClick={() => save(value)}
          >
            {label}
          </button>
        ))
      )}
      <button
        className={blankIsCurrent ? 'current' : ''}
        disabled={saving}
        onClick={() => save(null)}
      >
        Bỏ trống
      </button>
      {error && <span className="error">{error}</span>}
    </div>
  )
}
