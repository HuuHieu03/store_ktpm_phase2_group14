import { useEffect, useRef, useState } from 'react'
import { ArrowRight, ChevronLeft, ChevronRight, Clock3, Zap } from 'lucide-react'
import Art from './Art'
import { dateTime, money } from './domain'
import { discount, remaining, saleStatus, timeLeft } from './flash'

// Synchronize to the server clock. Refresh at a window boundary as well as on tab focus
// and periodically for other buyers' purchases and early stops.
export function useSales(api, admin, revision) {
  const [state, setState] = useState({})
  const [retry, setRetry] = useState(0)
  const [now, setNow] = useState(Date.now)
  useEffect(() => {
    let timer, controller
    async function load() {
      clearTimeout(timer)
      controller?.abort()
      controller = new AbortController()
      const { signal } = controller
      try {
        const data = await api(admin ? '/admin/flash-sales' : '/flash-sales', { signal })
        if (signal.aborted) return
        const server = Date.parse(data.serverTime)
        setNow(server)
        setState({ api, admin, data: data.items, offset: server - Date.now() })
      } catch (error) {
        if (signal.aborted) return
        setState(previous => ({ ...previous, api, admin,
          data: previous.api === api && previous.admin === admin ? previous.data : undefined, error: error.message }))
      }
      timer = setTimeout(load, 15000)
    }
    load()
    window.addEventListener('focus', load)
    return () => {
      clearTimeout(timer)
      controller?.abort()
      window.removeEventListener('focus', load)
    }
  }, [api, admin, revision, retry])
  const result = state.api === api && state.admin === admin ? state : {}
  const { data, offset = 0 } = result
  useEffect(() => {
    const boundaries = (data ?? []).flatMap(s => [Date.parse(s.startsAt), Date.parse(s.endsAt)])
    const next = boundaries.filter(time => time > now).sort((a, b) => a - b)[0]
    if (!next || next - now > 2147483647) return
    const timer = setTimeout(() => {
      setNow(Date.now() + offset)
      setRetry(n => n + 1)
    }, Math.max(0, next - Date.now() - offset) + 10)
    return () => clearTimeout(timer)
  }, [data, now, offset])
  const live = (data ?? []).filter(sale => saleStatus(sale, now) === 'Đang diễn ra')
  const offers = new Map(live.map(sale => [sale.productId, sale]))
  const signature = live.map(s => [s.id, s.sold, s.stockQuantity, s.salePrice].join('-')).join(',')
  return { ...result, now, offset, offers, live, signature, reload: () => setRetry(n => n + 1) }
}

export function Countdown({ until, offset }) {
  const [clock, tick] = useState(Date.now)
  useEffect(() => {
    const timer = setInterval(() => tick(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return <time className="sale-time" dateTime={until} title={dateTime(until)}>
    <Clock3/>{timeLeft(Date.parse(until) - clock - offset)}
  </time>
}

export function Percent({ sale }) {
  const value = discount(sale.originalPrice, sale.salePrice)
  return <span className="sale-percent"><Zap fill="currentColor"/>{value ? '−' + value + '%' : 'Sale'}</span>
}

export function SaleShelf({ sales, open }) {
  const rail = useRef(null)
  const { live, offset } = sales
  const upcoming = (sales.data ?? []).filter(s => saleStatus(s, sales.now) === 'Sắp diễn ra')
    .sort((a, b) => Date.parse(a.startsAt) - Date.parse(b.startsAt))
  const soon = !live.length
  const deals = soon ? upcoming : live
  if (!deals.length) return null
  const scroll = dir => rail.current.scrollBy({ left: dir * rail.current.firstElementChild.offsetWidth, behavior: 'smooth' })
  return <section className="sale-shelf" aria-label="Flash Sale">
    <div className="sale-heading">
      <h2><Zap fill="currentColor"/>Flash Sale</h2>
      <span>{soon ? 'Sắp diễn ra' : 'Đang diễn ra'}</span>
      {deals.length > 1 && <div className="row">
        <button aria-label="Ưu đãi trước" onClick={() => scroll(-1)}><ChevronLeft/></button>
        <button aria-label="Ưu đãi sau" onClick={() => scroll(1)}><ChevronRight/></button>
      </div>}
    </div>
    <div className="sale-rail" ref={rail}>
      {deals.map(sale => <button key={sale.id} className="sale-offer"
        onClick={() => open('detail', { id: sale.productId })}>
        <div className="sale-art"><Art sku={sale.sku}/><Percent sale={sale}/></div>
        <div className="sale-copy">
          <div className="row">{soon ? 'Bắt đầu sau' : 'Còn'} <Countdown until={soon ? sale.startsAt : sale.endsAt} offset={offset}/></div>
          <b>{sale.name}</b>
          <div><strong>{money(sale.salePrice)}</strong> <del>{money(sale.originalPrice)}</del></div>
          <progress value={sale.sold} max={sale.quota} aria-label="Số suất đã bán"/>
          <small>{soon ? 'Giá từ ' + dateTime(sale.startsAt) : 'Còn ' + remaining(sale) + ' suất ưu đãi'}</small>
        </div>
        {deals.length === 1 && <span className="sale-view">Xem sản phẩm <ArrowRight/></span>}
      </button>)}
    </div>
  </section>
}
