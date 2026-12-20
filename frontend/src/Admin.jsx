import { useState } from 'react'
import { Pencil, Plus, Trash2 } from 'lucide-react'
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

export function ProductForm({ item, api, errorBox, refresh, notify, run, ...ctx }) {
  function save(event) {
    const body = fields(event)
    body.price = Number(body.price)
    body.stockQuantity = Number(body.stockQuantity)
    run(async () => {
      if (item) {
        const fresh = await api('/products/' + item.id)
        if (fresh.version !== item.version || fresh.stockQuantity !== item.stockQuantity) {
          refresh()
          throw new Error('Sản phẩm vừa thay đổi. Đóng và mở lại để xem dữ liệu mới.')
        }
      }
      await api(item ? '/products/' + item.id : '/products', { method: item ? 'PUT' : 'POST', body })
      ctx.close()
      refresh()
      notify(item ? 'Đã lưu thay đổi' : 'Đã thêm sản phẩm')
    })
  }
  return <Modal {...ctx} title={item ? 'Sửa sản phẩm' : 'Thêm sản phẩm'}>
    <form onSubmit={save}>
      <label>Mã SKU<input required name="sku" maxLength="64" defaultValue={item?.sku} disabled={!!item}/></label>
      <label>Tên sản phẩm<input required name="name" maxLength="160" defaultValue={item?.name}/></label>
      <label>Mô tả<textarea name="description" maxLength="1000" defaultValue={item?.description}/></label>
      <label>Giá bán (đồng)<input required name="price" type="number" min="0.01" step="0.01"
        max="9999999999999.99" defaultValue={item?.price}/></label>
      <label>Tồn kho<input required name="stockQuantity" type="number" min="0" max="2147483647"
        defaultValue={item?.stockQuantity ?? 0}/></label>
      {errorBox}
      <button className="primary" disabled={ctx.busy}>Lưu sản phẩm</button>
    </form>
  </Modal>
}
