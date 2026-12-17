import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Minus, Plus, RefreshCw, Search, X } from 'lucide-react'

export function useData(api, path, revision = 0) {
  const [state, setState] = useState({})
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    if (!path) return
    const controller = new AbortController()
    const current = { path, api, revision }
    setState(current)
    api(path, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setState({ ...current, data })
    }).catch(error => {
      if (!controller.signal.aborted) setState({ ...current, error: error.message })
    })
    return () => controller.abort()
  }, [api, path, revision, retry])
  const fresh = state.api === api && state.path === path && state.revision === revision
  return {
    data: fresh ? state.data : undefined,
    error: fresh ? state.error : undefined,
    reload: () => setRetry(n => n + 1),
  }
}

export function Loading({ result }) {
  if (result.error) return <div className="empty" role="alert">
    <p>{result.error}</p><button onClick={result.reload}><RefreshCw/> Thử lại</button>
  </div>
  return <div className="empty" role="status">Đang tải…</div>
}

export function Modal({ title, close, busy, children, className }) {
  const ref = useRef(null)
  useEffect(() => {
    const dialog = ref.current
    dialog.showModal()
    return () => dialog.close()
  }, [])
  return <dialog className={className} ref={ref} aria-labelledby="modal-title" onCancel={event => {
    event.preventDefault()
    if (!busy) close()
  }}>
    <div className="row spread"><h2 id="modal-title">{title}</h2>
      <button className="icon" aria-label="Đóng" disabled={busy} onClick={close}><X/></button></div>
    {children}
  </dialog>
}

export function SearchBox({ value, onSearch, placeholder }) {
  const [text, setText] = useState(value)
  return <form role="search" className="search" onSubmit={event => {
    event.preventDefault()
    onSearch(text.trim())
  }}>
    <button className="icon" aria-label="Tìm kiếm"><Search/></button>
    <input aria-label={placeholder} placeholder={placeholder} value={text}
      onChange={event => setText(event.target.value)} />
    {(text || value) && <button type="button" className="icon" aria-label="Xóa tìm kiếm"
      onClick={() => { setText(''); onSearch('') }}><X/></button>}
  </form>
}

export function Pager({ data, change }) {
  if (data.totalPages <= 1 && data.page === 0) return null
  return <div className="row pager">
    <button disabled={!data.page} onClick={() => change(data.page - 1)}><ChevronLeft/> Trước</button>
    Trang {data.page + 1} / {Math.max(1, data.totalPages)}
    <button disabled={data.page + 1 >= data.totalPages} onClick={() => change(data.page + 1)}>Sau <ChevronRight/></button>
  </div>
}

export function Quantity({ value, max, change, busy }) {
  return <div className="row stepper">
    <button type="button" className="icon" disabled={busy || value <= 1} aria-label="Giảm số lượng"
      onClick={() => change(value - 1)}><Minus/></button>
    <strong>{value}</strong>
    <button type="button" className="icon" disabled={busy || value >= max} aria-label="Tăng số lượng"
      onClick={() => change(value + 1)}><Plus/></button>
  </div>
}
