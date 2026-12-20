import { useState } from 'react'
import { ChevronRight } from 'lucide-react'
import { dateTime, money, statuses, transitions } from './domain'
import { orderPath } from './api'
import { Loading, Modal, Pager, SearchBox, useData } from './ui'

export function Orders({ api, admin, open, revision }) {
  const [page, setPage] = useState(0)
  const [status, setStatus] = useState('')
  const [code, setCode] = useState('')
  const result = useData(api, orderPath(admin, code, status, page), revision)
  const orders = result.data
  return <>
    <h1>{'Đơn hàng của tôi'}</h1>
    <div className="toolbar">
      <select aria-label="Lọc trạng thái" value={status}
        onChange={event => { setStatus(event.target.value); setPage(0) }}>
        <option value="">Tất cả trạng thái</option>
        {Object.entries(statuses).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select>
      <SearchBox value={code} placeholder="Tìm mã đơn…" onSearch={q => { setCode(q); setPage(0) }}/>
    </div>
    {!orders ? <Loading result={result}/> : <>
      {!orders.items.length && <p className="empty">Không có đơn hàng phù hợp.</p>}
      <section className="panel">
        {orders.items.map(order => <button className="list-row order" key={order.id}
          onClick={() => open('order', order)}>
          <div className="grow"><strong>{order.orderCode}</strong><p>{dateTime(order.createdAt)} · {order.recipientName}</p></div>
          <span className={'badge ' + order.status}>{statuses[order.status]}</span>
          <strong>{money(order.totalAmount)}</strong><ChevronRight/>
        </button>)}
      </section>
      <Pager data={orders} change={setPage}/>
    </>}
  </>
}

const labels = { CONFIRMED: 'Xác nhận đơn', SHIPPING: 'Bắt đầu giao', COMPLETED: 'Hoàn tất đơn', CANCELLED: 'Hủy đơn' }

export function OrderDetail({ api, item, admin, run, errorBox, revision, refresh, notify, ...ctx }) {
  const path = '/orders/' + item.id
  const result = useData(api, path, revision)
  const order = result.data
  function update(status) {
    if (status === 'CANCELLED' && !window.confirm('Xác nhận hủy đơn ' + order.orderCode + '?')) return
    run(async () => {
      try {
        await api(path + '/cancel', { method: 'PATCH' })
        ctx.close()
        notify('Đã cập nhật đơn · ' + statuses[status])
      } finally { refresh() }
    })
  }
  const actions = order ? transitions(order.status, admin) : []
  return <Modal {...ctx} title={item.created ? 'Đặt hàng thành công' : 'Chi tiết đơn hàng'}>
    {!order ? <Loading result={result}/> : <>
      <div className="row spread wrap-row"><strong>{order.orderCode}</strong>
        <span className={'badge ' + order.status}>{statuses[order.status]}</span>
      </div>
      {order.status !== 'CANCELLED' && <ol className="progress">
        {Object.keys(statuses).filter(key => key !== 'CANCELLED').map((key, index) =>
          <li key={key} className={index <= Object.keys(statuses).indexOf(order.status) ? 'done' : ''}
            aria-current={order.status === key ? 'step' : undefined}>{statuses[key]}</li>)}
      </ol>}
      <div><small>{dateTime(order.createdAt)}</small><p>{order.recipientName} · {order.recipientPhone}</p>
        <p>{order.shippingAddress}</p></div>
      {order.items.map(line => <div key={line.id} className="row spread">
        <span>{line.quantity} × {line.productName}</span><strong>{money(line.lineTotal)}</strong>
      </div>)}
      <div className="row spread history"><strong>Tổng cộng</strong><strong>{money(order.totalAmount)}</strong></div>
      <div className="row wrap-row">{actions.map(status => <button key={status}
        className={status === 'CANCELLED' ? 'danger' : 'primary'} disabled={ctx.busy}
        onClick={() => update(status)}>{labels[status]}</button>)}</div>
    </>}
    {errorBox}
  </Modal>
}
