import { useState } from 'react'
import { ArrowLeft, ArrowRight, ShoppingBag, Trash2 } from 'lucide-react'
import { available, fields, money, total } from './domain'
import { Loading, Modal, Quantity, useData } from './ui'
import { Favorite } from './Catalog.jsx'
import { categories, categoryOf } from './catalog'
import Art from './Art'

export function ProductDetail({ api, item, user, add, open, errorBox, ...ctx }) {
  const result = useData(api, '/products/' + item.id)
  const p = result.data
  return <Modal {...ctx} title="Chi tiết sản phẩm" className="detail">
    {!p ? <Loading result={result}/> : <div className="detail-grid">
      <div className="preview"><Art sku={p.sku}/><Favorite product={p} {...ctx}/></div>
      <div className="detail-info">
        <small>{categories[categoryOf(p)]} · {p.sku}</small>
        <h2>{p.name}</h2>
        <strong className="detail-price">{money(p.price)}</strong>
        <p>{p.description}</p>
        <span>{p.stockQuantity ? 'Còn ' + p.stockQuantity + ' sản phẩm' : 'Hết hàng'}</span>
        {errorBox}
      </div>
    </div>}
  </Modal>
}
