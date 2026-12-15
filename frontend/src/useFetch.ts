import { useCallback, useEffect, useRef, useState } from 'react'

export const messageOf = (error: unknown) =>
  error instanceof Error ? error.message : String(error)

/** Gọi load khi mở trang và sau mỗi pollMs. load phải ổn định (hàm ngoài component hoặc useCallback). */
export function useFetch<T>(load: () => Promise<T>, pollMs?: number) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState<string>()
  const latest = useRef(0)

  const reload = useCallback(async () => {
    const ticket = ++latest.current // bỏ qua phản hồi cũ về sau phản hồi mới
    try {
      const next = await load()
      if (ticket !== latest.current) return
      setData(next)
      setError(undefined)
    } catch (e) {
      if (ticket === latest.current) setError(messageOf(e))
    }
  }, [load])

  useEffect(() => {
    const first = setTimeout(reload, 0)
    const tickets = latest
    const timer = pollMs ? setInterval(reload, pollMs) : undefined
    return () => {
      clearTimeout(first)
      clearInterval(timer)
      tickets.current++ // phản hồi về sau khi rời trang thì bỏ
    }
  }, [reload, pollMs])

  return { data, error, reload }
}
