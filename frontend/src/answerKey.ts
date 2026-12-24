import type { ExamKey } from './api/client'

const MAX_SCORE = 10
// câu: P1.01, P2.01.a, "1", "Câu 1"; rồi đáp án; rồi điểm (không bắt buộc)
const LINE =
  /^(?:câu\s*)?(P\d\.\d{2}(?:\.[a-d])?|\d{1,3})(?:\s*[.):;,=]\s*|\s*-\s*(?=[A-Z])|\s+)([^\s;,]+|-?\d+,\d+)(?:(?:\s*;\s*|\s*,\s*|\s+)(\d+(?:[.,]\d+)?))?[\s;,]*$/i

/** Câu 100 trở đi là P2.00, giống cách case 1 đánh số. */
const questionId = (n: number) => `P${1 + Math.floor(n / 100)}.${String(n % 100).padStart(2, '0')}`

/** Đọc file đáp án. Dòng không ghi điểm thì chia đều thang 10. */
export function parseKeyFile(content: string): ExamKey {
  const rows: { id: string; answer: string; points?: number }[] = []
  const seen = new Set<string>()
  const lines = content.replace(/^\uFEFF/, '').split(/\r?\n/)

  for (const [i, raw] of lines.entries()) {
    const line = raw.trim()
    if (!line) continue
    const match = LINE.exec(line)
    if (!match) {
      if (rows.length === 0 && !/^(câu\s*)?(\d|P\d)/i.test(line)) continue // dòng tiêu đề
      throw new Error(`Dòng ${i + 1} không đọc được: "${line}". Ví dụ đúng: 1 A`)
    }
    const [, question = '', answer = '', points] = match
    const plain = /^\d+$/.test(question)
    const id = plain ? questionId(Number(question)) : `P${question.slice(1).toLowerCase()}`
    if (plain && !/^[ABCD]$/i.test(answer)) {
      throw new Error(`Dòng ${i + 1}: đáp án "${answer}" không phải A, B, C hoặc D`)
    }
    if (seen.has(id)) throw new Error(`Dòng ${i + 1}: câu ${question} bị trùng`)
    seen.add(id)
    const value = points ? Number(points.replace(',', '.')) : undefined
    rows.push({ id, answer: answer.toUpperCase(), points: value })
  }
  if (rows.length === 0) throw new Error('File không có câu nào')

  const even = MAX_SCORE / rows.length
  return Object.fromEntries(rows.map((r) => [r.id, { answer: r.answer, points: r.points ?? even }]))
}

/** Mã đề lấy từ tên file: bỏ dấu, chỉ giữ chữ, số, - và _, tối đa 20 ký tự cuối. */
export function keyName(filename: string): string {
  const name = filename
    .replace(/\.[^.]*$/, '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .replace(/[^A-Za-z0-9_-]+/g, '_')
  return name.slice(-20) || 'dap_an'
}
