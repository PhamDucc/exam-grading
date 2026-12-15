import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

export type SheetSummary = components['schemas']['SheetSummary']
export type SheetDetail = components['schemas']['SheetDetail']
export type AnswerOut = components['schemas']['AnswerOut']
export type ReviewItem = components['schemas']['ReviewItem']
export type ResultRow = components['schemas']['ResultRow']
export type ExamKey = Record<string, components['schemas']['KeyItem']>

const client = createClient<paths>()

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** FastAPI trả detail là chuỗi, hoặc là danh sách lỗi khi dữ liệu sai kiểu. */
function errorMessage(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | undefined)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: { msg: string }) => d.msg).join('; ')
  return status >= 500 ? 'Không gọi được backend' : `Lỗi ${status}`
}

async function unwrap<T>(
  call: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await call
  if (!response.ok || data === undefined) {
    throw new ApiError(response.status, errorMessage(error, response.status))
  }
  return data
}

export const api = {
  listSheets: () => unwrap(client.GET('/api/sheets')),

  getSheet: (sheet_id: string) =>
    unwrap(client.GET('/api/sheets/{sheet_id}', { params: { path: { sheet_id } } })),

  /** files là các trang của MỘT phiếu. */
  uploadSheet: (files: File[], caseNumber: number) =>
    unwrap(
      client.POST('/api/sheets', {
        body: { files: [], case: caseNumber }, // file thật nằm trong FormData bên dưới
        bodySerializer: () => {
          const form = new FormData()
          for (const file of files) form.append('files', file)
          form.append('case', String(caseNumber))
          return form
        },
      }),
    ),

  patchSheet: (sheet_id: string, body: components['schemas']['SheetPatch']) =>
    unwrap(client.PATCH('/api/sheets/{sheet_id}', { params: { path: { sheet_id } }, body })),

  listReviews: () => unwrap(client.GET('/api/reviews')),

  saveAnswer: (sheet_id: string, question_id: string, answer: string | null) =>
    unwrap(
      client.PATCH('/api/sheets/{sheet_id}/answers/{question_id}', {
        params: { path: { sheet_id, question_id } },
        body: { answer },
      }),
    ),

  getKey: async (exam_code: string): Promise<ExamKey> => {
    const keys = await unwrap(
      client.GET('/api/answer-keys/{exam_code}', { params: { path: { exam_code } } }),
    )
    return keys[exam_code] ?? {}
  },

  putKey: (exam_code: string, body: ExamKey) =>
    unwrap(client.PUT('/api/answer-keys/{exam_code}', { params: { path: { exam_code } }, body })),

  listResults: () => unwrap(client.GET('/api/results')),
}

export const cropUrl = (sheetId: string, questionId: string) =>
  `/api/sheets/${sheetId}/crops/${questionId}`

export const RESULTS_CSV_URL = '/api/results.csv'
