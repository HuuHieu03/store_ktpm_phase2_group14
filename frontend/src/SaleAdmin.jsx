import { useState } from 'react'
import { Plus, Zap } from 'lucide-react'
import Art from './Art'
import { dateTime, fields, money } from './domain'
import { discount, localInput, saleStatus } from './flash'
import { Loading, Modal } from './ui'

export function SaleAdmin({ sales, api, run, busy, refresh, notify, open }) {
  function stop(sale) {
    if (!window.confirm('Dừng Flash Sale cho “' + sale.name + '”? Các đơn đã đặt vẫn giữ giá cũ.')) return
    run(async () => {
      await api('/admin/flash-sales/' + sale.id + '/stop', { method: 'PATCH' })
      refresh()
      notify('Đã dừng Flash Sale')
    })
  }
  const rows = (sales.data ?? []).map(sale => ({ ...sale, status: saleStatus(sale, sales.now),
    ended: sale.stopped || Date.parse(sale.endsAt) <= sales.now }))
    .sort((a, b) => Number(a.ended) - Number(b.ended) || (a.ended ? 0 : Date.parse(a.startsAt) - Date.parse(b.startsAt)))
  return <>
    <div className="toolbar"><h1>Flash Sale</h1>
      <button disabled={busy} className="primary" onClick={() => open('sale')}><Plus/>Tạo Flash Sale</button></div>
    {sales.error && sales.data && <p className="error" role="alert">{sales.error}</p>}
    {!sales.data ? <Loading result={sales}/> : !rows.length ?
      <section className="empty"><Zap/><h3>Chưa có Flash Sale</h3>
        <p>Chọn sản phẩm, giá ưu đãi và khung giờ để bắt đầu.</p></section> :
      <section className="panel">{rows.map(sale => <div className="list-row sale-admin" key={sale.id}>
        <Art sku={sale.sku}/>
        <div className="grow"><strong>{sale.name}</strong><p>{sale.sku} · {money(sale.salePrice)} <del>{money(sale.originalPrice)}</del></p>
          <small>{dateTime(sale.startsAt)} – {dateTime(sale.endsAt)}</small></div>
        <div><span className={'badge ' + (sale.ended ? '' : sale.status === 'Đang diễn ra' ? 'COMPLETED' : 'PENDING')}>{sale.status}</span>
          <p>Đã bán {sale.sold}/{sale.quota} suất</p></div>
        {!sale.ended && <button disabled={busy} onClick={() => stop(sale)}>Dừng</button>}
      </div>)}</section>}
  </>
}

export function SaleForm({ catalog, sales, item, api, errorBox, run, refresh, notify, ...ctx }) {
  const [id, select] = useState(item?.id ?? '')
  const [price, setPrice] = useState('')
  const [start] = useState(() => Date.now() + sales.offset)
  const product = catalog.data?.find(p => p.id === Number(id))
  const validPrice = product && price > 0 && price < product.price
  function save(event) {
    const data = fields(event)
    run(async () => {
      const startsAt = new Date(data.startsAt)
      const endsAt = new Date(data.endsAt)
      if (startsAt >= endsAt || endsAt.getTime() <= Date.now() + sales.offset)
        throw new Error('Chọn giờ kết thúc sau giờ bắt đầu và sau hiện tại.')
      if (!validPrice) throw new Error('Giá ưu đãi phải thấp hơn giá bán.')
      await api('/admin/flash-sales', { method: 'POST', body: {
        productId: product.id, salePrice: Number(price), quota: Number(data.quota), startsAt, endsAt,
      } })
      ctx.close()
      refresh()
      notify('Đã tạo Flash Sale')
    })
  }
  return <Modal {...ctx} title="Tạo Flash Sale">
    {!catalog.data ? <Loading result={catalog}/> : <form onSubmit={save}>
      <label>Sản phẩm<select required value={id} onChange={event => { select(event.target.value); setPrice('') }}>
        <option value="">Chọn sản phẩm</option>
        {catalog.data.map(p => <option key={p.id} value={p.id} disabled={!p.stockQuantity}>
          {p.name} · {p.sku}{!p.stockQuantity && ' · Hết hàng'}
        </option>)}
      </select></label>
      {product && <div className="row sale-selection"><Art sku={product.sku}/>
        <div><strong>{money(product.price)}</strong><p>Tồn kho {product.stockQuantity}</p></div>
        {validPrice && <b>Giảm {discount(product.price, price)}%</b>}
      </div>}
      <div className="range">
        <label>Giá ưu đãi (₫)<input type="number" min="0.01" step="0.01" required value={price}
          onChange={e => setPrice(e.target.value)} placeholder="Nhập giá"/></label>
        <label>Số suất<input type="number" name="quota" required min="1" max={product?.stockQuantity} defaultValue="1"/></label>
      </div>
      <label>Bắt đầu<input type="datetime-local" name="startsAt" required defaultValue={localInput(start)}/></label>
      <label>Kết thúc<input type="datetime-local" name="endsAt" required defaultValue={localInput(start + 3600000)}/></label>
      <small>Giờ trên thiết bị của bạn. Mỗi sản phẩm bán ra dùng một suất. Thêm vào giỏ chưa giữ suất.</small>
      {errorBox}
      <button disabled={ctx.busy || !product} className="primary"><Zap/>Tạo Flash Sale</button>
    </form>}
  </Modal>
}
