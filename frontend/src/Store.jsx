import { useState } from 'react'
import { ArrowLeft, ArrowRight, ShoppingBag, Trash2 } from 'lucide-react'
import { Countdown, Percent } from './FlashSale'
import { priceProduct, remaining } from './flash'
import { checkoutAttempt } from './api'
import { available, fields, money, total } from './domain'
import { Loading, Modal, Quantity, useData } from './ui'
import { Favorite } from './Catalog.jsx'
import { categories, categoryOf } from './catalog'
import Art from './Art'

export function ProductDetail({ api, item, user, add, open, errorBox, ...ctx }) {
  const result = useData(api, '/products/' + item.id)
  const p = priceProduct(result.data, ctx.sales.offers.get(item.id))
  const upcoming = ctx.sales.data?.filter(s => s.productId === item.id && Date.parse(s.startsAt) > ctx.sales.now)
    .sort((a, b) => Date.parse(a.startsAt) - Date.parse(b.startsAt))[0]
  const [quantity, change] = useState(item.quantity ?? 1)
  return <Modal {...ctx} title="Chi tiết sản phẩm" className="detail">
    {!p ? <Loading result={result}/> : <div className="detail-grid">
      <div className="preview"><Art sku={p.sku}/><Favorite product={p} {...ctx}/></div>
      <div className="detail-info">
        <small>{categories[categoryOf(p)]} · {p.sku}</small>
        <h2>{p.name}</h2>
        <div className="row wrap-row">
          <strong className="detail-price">{money(p.price)}</strong>
          {p.flashSale && <><del>{money(p.flashSale.originalPrice)}</del><Percent sale={p.flashSale}/></>}
        </div>
        {p.flashSale ? <div className="sale-note row spread wrap-row"><b>Flash Sale · Còn {p.stockQuantity} suất</b>
          <Countdown until={p.flashSale.endsAt} offset={ctx.sales.offset}/></div> :
          upcoming && <div className="sale-note">Flash Sale {money(upcoming.salePrice)} sau <Countdown until={upcoming.startsAt} offset={ctx.sales.offset}/></div>}
        <p>{p.description}</p>
        <div className="row spread">
          {p.stockQuantity > 0 && <Quantity value={quantity} max={p.stockQuantity} change={change} busy={ctx.busy}/>}
          {p.flashSale ? <small>Đặt hàng để giữ suất</small> : <span className={p.stockQuantity ? 'stock' : 'sold'}>{p.stockQuantity ? 'Còn ' + p.stockQuantity + ' sản phẩm' : 'Hết hàng'}</span>}
        </div>
        {p.stockQuantity > 0 && <>
          <button disabled={ctx.busy || quantity > p.stockQuantity} onClick={() => add(p, quantity)}><ShoppingBag/> Thêm vào giỏ</button>
          <button className="primary" disabled={ctx.busy || quantity > p.stockQuantity} onClick={() => user
            ? open('checkout', { productId: p.id, sku: p.sku, name: p.name, quantity, unitPrice: p.price, flashSale: p.flashSale })
            : open('login', { product: { ...p, quantity } })}>Mua ngay <ArrowRight/></button>
        </>}
        {errorBox}
      </div>
    </div>}
  </Modal>
}

export function Cart({ cart, navigate, api, refresh, run, busy, open }) {
  const lines = cart.data
  function update(id, quantity) {
    run(async () => {
      if (!id && !window.confirm('Xóa tất cả sản phẩm trong giỏ?')) return
      try {
        await api(id ? '/cart/items/' + id : '/cart', quantity
          ? { method: 'PUT', body: { quantity } } : { method: 'DELETE' })
      } finally { refresh() }
    })
  }
  if (!lines) return <Loading result={cart}/>
  const count = lines.reduce((sum, line) => sum + line.quantity, 0)
  return <>
    <div className="toolbar"><h1>Giỏ hàng <span className="count">{count}</span></h1>
      {!!lines.length && <button disabled={busy} onClick={() => update()}>Xóa tất cả</button>}</div>
    {!lines.length ? <div className="empty"><ShoppingBag/><h3>Giỏ hàng của bạn đang trống</h3>
      <button onClick={() => navigate('home')}>Xem sản phẩm <ArrowRight/></button></div>
      : <div className="cart-layout"><section className="panel">
        {lines.map(line => <div key={line.productId} className="list-row">
          <Art sku={line.sku}/>
          <div className="grow"><strong>{line.name}</strong><p>{money(line.unitPrice)} {line.flashSale && <del>{money(line.flashSale.originalPrice)}</del>}</p>
            {line.flashSale && <small className="sale-text">Flash Sale · Còn {remaining(line.flashSale)} suất</small>}
            {line.flashSale && line.quantity > remaining(line.flashSale) && <p className="error">Hãy giảm số lượng để đặt hàng.</p>}
            {!available(line) && <p className="error">{line.productStatus !== 'ACTIVE'
              ? 'Sản phẩm ngừng bán' : 'Chỉ còn ' + line.stockQuantity + ' sản phẩm'}</p>}</div>
          <Quantity busy={busy} value={line.quantity} max={line.flashSale ? remaining(line.flashSale) : line.stockQuantity}
            change={q => update(line.productId, q)}/>
          <strong>{money(total([line]))}</strong>
          <button className="icon" disabled={busy} aria-label={'Xóa ' + line.name}
            onClick={() => update(line.productId)}><Trash2/></button>
        </div>)}
        <div className="list-row"><button className="back" onClick={() => navigate('home')}><ArrowLeft/> Tiếp tục mua sắm</button></div>
      </section>
      <aside className="panel summary">
        <h3>Tóm tắt đơn hàng</h3>
        <div className="row spread"><span>Tạm tính ({count} sản phẩm)</span><strong>{money(total(lines))}</strong></div>
        <div className="row spread history"><strong>Tổng cộng</strong><strong className="detail-price">{money(total(lines))}</strong></div>
        <button className="primary" disabled={busy || !lines.every(line => available(line) && (!line.flashSale || line.quantity <= remaining(line.flashSale)))}
          onClick={() => open('checkout')}>Tiến hành đặt hàng <ArrowRight/></button>
      </aside></div>}
  </>
}

export function Checkout({ item, cart, user, run, api, navigate, open, errorBox, ...ctx }) {
  const [attempt] = useState(checkoutAttempt)
  // Keep the displayed quote stable while the buyer enters their address.
  const [lines] = useState(() => item ? [item] : cart.data)
  const [changed, setChanged] = useState(false)
  const stale = changed || lines.some(line => line.flashSale && ctx.sales.data &&
    ctx.sales.offers.get(line.productId)?.id !== line.flashSale.id)
  const savings = total(lines.map(line => ({ ...line, unitPrice: line.flashSale?.originalPrice ?? line.unitPrice }))) - total(lines)
  function review() {
    ctx.refresh()
    if (item) open('detail', { id: item.productId, quantity: item.quantity })
    else ctx.close()
  }
  function place(event) {
    const body = fields(event)
    if (stale) return
    body.expectedTotal = total(lines)
    if (item) body.items = [{ productId: item.productId, quantity: item.quantity }]
    run(async () => {
      let order
      try {
        order = await api(item ? '/orders' : '/cart/checkout', {
          method: 'POST', body, key: attempt(body),
        })
      } catch (error) {
        if (error.code === 'BUSINESS_CONFLICT') setChanged(true)
        throw error
      }
      navigate('orders')
      open('order', { ...order, created: true })
    })
  }
  return <Modal {...ctx} title="Thông tin nhận hàng">
    <div className="checkout-items">{lines.map(line => <div className="row" key={line.productId}>
      <Art sku={line.sku}/><span className="grow">{line.quantity} × {line.name}</span><strong>{money(total([line]))}</strong>
    </div>)}
      {savings > 0 && <p className="sale-text">Tiết kiệm {money(savings)} với Flash Sale</p>}
      <div className="row spread history"><strong>Tổng cộng</strong><strong className="detail-price">{money(total(lines))}</strong></div>
    </div>
    <form onSubmit={place}>
      <label>Họ tên người nhận<input required name="recipientName" maxLength="120" autoComplete="name" defaultValue={user.fullName}/></label>
      <label>Số điện thoại<input required type="tel" name="recipientPhone" maxLength="30" autoComplete="tel"/></label>
      <label>Địa chỉ giao hàng<textarea required name="shippingAddress" maxLength="500" autoComplete="street-address"/></label>
      {errorBox}
      {stale ? <>
        {!errorBox && <p role="alert" className="error">Ưu đãi đã thay đổi. Vui lòng kiểm tra lại giá.</p>}
        <button type="button" className="primary" disabled={ctx.busy} onClick={review}>Xem lại {item ? 'sản phẩm' : 'giỏ hàng'}</button>
      </> : <button className="primary" disabled={ctx.busy}>{ctx.busy ? 'Đang đặt hàng…' : 'Xác nhận đặt hàng'}</button>}
    </form>
  </Modal>
}
