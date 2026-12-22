import { useState } from 'react'
import { PackageOpen, Pencil, Plus, Trash2, Zap } from 'lucide-react'
import { productPath } from './api'
import { dateTime, fields, money } from './domain'
import { Loading, Modal, Pager, SearchBox, useData } from './ui'
import Art from './Art'

export function Products({ api, revision, busy, run, open, refresh, notify }) {
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const result = useData(api, productPath(query, page), revision)
  const products = result.data
  function remove(product) {
    if (!window.confirm('Ngừng bán “' + product.name + '”? Sản phẩm sẽ bị ẩn khỏi danh mục.')) return
    run(async () => {
      await api('/products/' + product.id, { method: 'DELETE' })
      if (products.items.length === 1 && page > 0) setPage(page - 1)
      refresh()
      notify('Đã ngừng bán sản phẩm')
    })
  }
  return <>
    <div className="toolbar"><h1>Sản phẩm & kho</h1>
      <button className="primary" disabled={busy} onClick={() => open('edit')}><Plus/>Thêm sản phẩm</button></div>
    <div className="toolbar"><h3>Đang bán {products && <sup>{products.totalElements}</sup>}</h3>
      <SearchBox value={query} placeholder="Tìm sản phẩm…" onSearch={q => { setQuery(q); setPage(0) }}/></div>
    {!products ? <Loading result={result}/> : <>
      {!products.items.length && <p className="empty">Không có sản phẩm phù hợp.</p>}
      <section className="panel">
        {products.items.map(p => <div key={p.id} className="list-row inventory-row">
          <Art sku={p.sku}/>
          <div className="grow"><strong>{p.name}</strong><p>{p.sku} · {money(p.price)}</p></div>
          <span className={p.stockQuantity ? 'stock' : 'sold'}>{p.stockQuantity ? 'Tồn kho ' + p.stockQuantity : 'Hết hàng'}</span>
          <div className="row">
            <button disabled={busy || !p.stockQuantity} onClick={() => open('sale', p)}><Zap/>Sale</button>
            <button disabled={busy} onClick={() => open('inventory', p)}><PackageOpen/> Kho</button>
            <button disabled={busy} onClick={() => open('edit', p)}><Pencil/> Sửa</button>
            <button className="icon danger" disabled={busy} aria-label={'Ngừng bán ' + p.name}
              onClick={() => remove(p)}><Trash2/></button>
          </div>
        </div>)}
      </section>
      <Pager data={products} change={setPage}/>
    </>}
  </>
}

export function ProductForm({ item: listed, api, errorBox, refresh, notify, run, ...ctx }) {
  // The list may come from a cached page, so read the version to edit from the product itself.
  const result = useData(api, listed && '/products/' + listed.id)
  const item = result.data
  function save(event) {
    const body = fields(event)
    body.price = Number(body.price)
    if (item) body.version = item.version
    else body.stockQuantity = Number(body.stockQuantity)
    run(async () => {
      try {
        await api(item ? '/products/' + item.id : '/products', { method: item ? 'PUT' : 'POST', body })
      } catch (error) {
        if (!item || error.status !== 409) throw error
        refresh()
        throw new Error('Sản phẩm vừa thay đổi. Đóng và mở lại để xem dữ liệu mới.')
      }
      ctx.close()
      refresh()
      notify(item ? 'Đã lưu thay đổi' : 'Đã thêm sản phẩm')
    })
  }
  return <Modal {...ctx} title={listed ? 'Sửa sản phẩm' : 'Thêm sản phẩm'}>
    {listed && !item ? <Loading result={result}/> : <form onSubmit={save}>
      <label>Mã SKU<input required name="sku" maxLength="64" defaultValue={item?.sku} disabled={!!item}/></label>
      <label>Tên sản phẩm<input required name="name" maxLength="160" defaultValue={item?.name}/></label>
      <label>Mô tả<textarea name="description" maxLength="1000" defaultValue={item?.description}/></label>
      <label>Giá bán (đồng)<input required name="price" type="number" min="0.01" step="0.01"
        max="9999999999999.99" defaultValue={item?.price}/></label>
      {!item && <label>Tồn kho<input required name="stockQuantity" type="number" min="0" max="2147483647"
        defaultValue="0"/></label>}
      {errorBox}
      <button className="primary" disabled={ctx.busy}>Lưu sản phẩm</button>
    </form>}
  </Modal>
}

const movements = { OPENING_BALANCE: 'Tồn đầu kỳ', SALE: 'Bán hàng', ADJUSTMENT_IN: 'Nhập kho',
  ADJUSTMENT_OUT: 'Xuất kho', SALE_REVERSAL: 'Hoàn kho' }

export function Inventory({ item, api, revision, errorBox, run, refresh, notify, ...ctx }) {
  const path = '/admin/products/' + item.id + '/inventory'
  const [page, setPage] = useState(0)
  const result = useData(api, path + '?page=' + page + '&size=10', revision)
  const history = result.data
  function adjust(event) {
    const body = fields(event)
    body.quantityChange = Number(body.quantityChange)
    run(async () => {
      if (!body.quantityChange) throw new Error('Hãy nhập số lượng khác 0.')
      const movement = await api(path + '/adjustments', { method: 'POST', body })
      ctx.close()
      refresh()
      notify('Đã điều chỉnh. Tồn kho mới là ' + movement.stockAfter)
    })
  }
  return <Modal {...ctx} title="Điều chỉnh kho">
    <div><strong>{item.name}</strong><p>{item.sku} · Tồn kho {item.stockQuantity}</p></div>
    <form onSubmit={adjust}>
      <label>Thay đổi số lượng<input required type="number" name="quantityChange" min={-item.stockQuantity}
        max={2147483647 - item.stockQuantity} placeholder="Nhập 5 để thêm, -5 để giảm"/></label>
      <label>Ghi chú<input name="note" maxLength="500"/></label>
      {errorBox}
      <button className="primary" disabled={ctx.busy}>Cập nhật kho</button>
    </form>
    <h3>Lịch sử kho</h3>
    {!history ? <Loading result={result}/> : !history.items.length ? <p>Chưa có biến động.</p> :
      history.items.map(m => <div key={m.id} className="history">
        <strong>{movements[m.type] ?? m.type} · {m.stockBefore} → {m.stockAfter}</strong>
        <p>{dateTime(m.createdAt)}{m.note && ' · ' + m.note}</p>
      </div>)}
    {history && <Pager data={history} change={setPage}/>}
  </Modal>
}
