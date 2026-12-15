import { useState } from 'react'
import { api, ApiError, type ExamKey } from '../api/client'
import { messageOf } from '../useFetch'

/** Mỗi dòng: mã câu, đáp án, điểm. Định dạng đáp án do backend kiểm tra. */
function parse(text: string): ExamKey {
  const key: ExamKey = {}
  for (const [i, line] of text.split('\n').entries()) {
    if (!line.trim()) continue
    const [id, answer, points, ...rest] = line.trim().split(/\s+/)
    const value = Number(points?.replace(',', '.'))
    if (!id || !answer || !points || rest.length > 0 || Number.isNaN(value)) {
      throw new Error(`Dòng ${i + 1} phải có dạng: P1.01 A 0,25`)
    }
    if (id in key) throw new Error(`Dòng ${i + 1}: câu ${id} bị trùng`)
    key[id] = { answer, points: value }
  }
  if (Object.keys(key).length === 0) throw new Error('Chưa nhập câu nào')
  return key
}

const format = (key: ExamKey) =>
  Object.entries(key)
    .map(([id, item]) => `${id} ${item.answer} ${String(item.points).replace('.', ',')}`)
    .join('\n')

export function KeysPage() {
  const [examCode, setExamCode] = useState('')
  const [text, setText] = useState('')
  const [message, setMessage] = useState<{ ok: boolean; text: string }>()

  async function load() {
    try {
      setText(format(await api.getKey(examCode.trim())))
      setMessage(undefined)
    } catch (e) {
      // Chưa có đáp án thì giữ nguyên phần đang gõ
      const isNew = e instanceof ApiError && e.status === 404
      setMessage({ ok: isNew, text: messageOf(e) })
    }
  }

  async function save() {
    try {
      const key = parse(text)
      await api.putKey(examCode.trim(), key)
      setMessage({ ok: true, text: `Đã lưu ${Object.keys(key).length} câu cho mã đề ${examCode}` })
    } catch (e) {
      setMessage({ ok: false, text: messageOf(e) })
    }
  }

  return (
    <form
      className="panel column"
      onSubmit={(e) => {
        e.preventDefault()
        void save()
      }}
    >
      <div>
        <label>
          Mã đề{' '}
          <input
            value={examCode}
            onChange={(e) => setExamCode(e.target.value)}
            placeholder="101"
            size={8}
          />
        </label>{' '}
        <button type="button" disabled={!examCode.trim()} onClick={load}>
          Xem đáp án đã lưu
        </button>
      </div>
      <label htmlFor="key-text">
        Mỗi dòng một câu: mã câu, đáp án, điểm. Câu Đúng/Sai ghi D (Đúng) hoặc S (Sai).
      </label>
      <textarea
        id="key-text"
        rows={16}
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={'P1.01 A 0,25\nP2.01.a D 0,25\nP3.01 -1,5 0,5'}
      />
      <div>
        <button className="primary" disabled={!examCode.trim()}>
          Lưu đáp án
        </button>{' '}
        {message && <span className={message.ok ? 'ok' : 'error'}>{message.text}</span>}
      </div>
    </form>
  )
}
