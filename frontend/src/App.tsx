import { useEffect, useState } from 'react'
import { KeysPage } from './pages/KeysPage'
import { ResultsPage } from './pages/ResultsPage'
import { ReviewsPage } from './pages/ReviewsPage'
import { SheetsPage } from './pages/SheetsPage'

const PAGES = [
  { hash: '#phieu', label: 'Phiếu', Page: SheetsPage },
  { hash: '#duyet', label: 'Duyệt', Page: ReviewsPage },
  { hash: '#dap-an', label: 'Đáp án', Page: KeysPage },
  { hash: '#diem', label: 'Điểm', Page: ResultsPage },
] as const

export function App() {
  const [hash, setHash] = useState(location.hash)

  useEffect(() => {
    const onChange = () => setHash(location.hash)
    addEventListener('hashchange', onChange)
    return () => removeEventListener('hashchange', onChange)
  }, [])

  const current = PAGES.find((p) => p.hash === hash) ?? PAGES[0]
  return (
    <>
      <nav>
        <b>Chấm trắc nghiệm</b>
        {PAGES.map((p) => (
          <a key={p.hash} href={p.hash} aria-current={p === current ? 'page' : undefined}>
            {p.label}
          </a>
        ))}
      </nav>
      <main>
        <current.Page />
      </main>
    </>
  )
}
