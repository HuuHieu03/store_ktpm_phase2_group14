import { useEffect, useRef, useState } from 'react'
import { Heart, Package, Search, ShoppingCart, UserRound, X, ArrowUpRight, Boxes, Zap } from 'lucide-react'
import Art from './Art'
import { selectProducts } from './catalog'
import { money } from './domain'

function QuickSearch({ products, query, search, open }) {
  const [text, setText] = useState(query)
  const [focused, setFocused] = useState(false)
  const input = useRef(null)
  useEffect(() => setText(query), [query])
  useEffect(() => {
    function shortcut(event) {
      if (event.key !== '/' || event.ctrlKey || event.metaKey ||
        event.target.matches('input, textarea, select, [contenteditable]') || document.querySelector('dialog[open]')) return
      event.preventDefault()
      input.current?.focus()
    }
    document.addEventListener('keydown', shortcut)
    return () => document.removeEventListener('keydown', shortcut)
  }, [])
  const matches = text.trim() ? selectProducts(products, { query: text }).slice(0, 4) : []
  function submit(value) {
    input.current.blur()
    setFocused(false)
    search(value.trim())
  }
  return <form className="quick-search" role="search" onSubmit={e => { e.preventDefault(); submit(text) }}
    onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setFocused(false) }}
    onKeyDown={e => { if (e.key === 'Escape') input.current.blur() }}>
    <button className="icon" aria-label="Tìm kiếm"><Search/></button>
    <input ref={input} value={text} maxLength="100" placeholder="Tìm sản phẩm, mã SKU…" aria-label="Tìm sản phẩm"
      onFocus={() => setFocused(true)} onChange={e => setText(e.target.value)}/>
    {text ? <button className="icon" type="button" aria-label="Xóa tìm kiếm" onClick={() => { setText(''); submit('') }}><X/></button>
      : <kbd>/</kbd>}
    {focused && !!text.trim() && <div className="suggestions">
      {matches.map(p => <button type="button" key={p.id} onClick={() => {
        setFocused(false)
        setText(query)
        open('detail', p)
      }}><Art sku={p.sku}/><span>{p.name}</span><strong>{money(p.price)}</strong></button>)}
      <button className="all-results">{matches.length ? 'Xem tất cả kết quả' : 'Không tìm thấy sản phẩm'}<ArrowUpRight/></button>
    </div>}
  </form>
}

export function Brand({ home }) {
  return <button className="brand" onClick={home} aria-label="Góc Máy · Trang chủ">
    <svg width="38" height="38" viewBox="0 0 40 40" fill="none" aria-hidden="true">
      <path d="M20 1 37 10.5 30 14.5 20 9 9 15v11l11 6 10-5.5v-4L20 28l-6-3.5v-7L20 14l4 2.2-6 3.6 2 1.2 17-9.5v19L20 40 2 30V11Z" fill="currentColor"/>
    </svg>Góc Máy
  </button>
}

export function ShopHeader({ admin, busy, user, count, catalog, page, navigate, open, favorites, filters, browse }) {
  const visit = to => user ? navigate(to) : open('login', { page: to })
  const savedCount = catalog.data?.filter(product => favorites.includes(product.sku)).length ?? 0
  return <header><div className="wrap topbar">
    <Brand home={() => !busy && (admin ? navigate('home') : browse())}/>
    {admin ? <nav>
      <button disabled={busy} className={page === 'home' ? 'active' : ''} onClick={() => navigate('home')}><Boxes/>Sản phẩm & kho</button>
      <button disabled={busy} className={page === 'sales' ? 'active' : ''} onClick={() => navigate('sales')}><Zap/>Flash Sale</button>
      <button disabled={busy} className={page === 'orders' ? 'active' : ''} onClick={() => navigate('orders')}><Package/>Quản lý đơn</button>
    </nav> : <QuickSearch products={catalog.data ?? []} query={page === 'home' ? filters.query : ''}
      search={query => browse({ query })} open={open}/>}
    <div className="row actions">
      {!admin && <>
        <button className={'tool orders-link ' + (page === 'orders' ? 'selected' : '')} disabled={busy}
          aria-label="Đơn hàng" onClick={() => visit('orders')}><Package/><span>Đơn hàng</span></button>
        <button className={'tool ' + (page === 'saved' ? 'selected' : '')} aria-label="Yêu thích" title="Yêu thích"
          disabled={busy} onClick={() => navigate('saved')}><Heart/>{!!savedCount && <b>{savedCount}</b>}</button>
        <button className={'tool ' + (page === 'cart' ? 'selected' : '')} disabled={busy}
          aria-label={'Giỏ hàng, ' + count + ' sản phẩm'} title="Giỏ hàng" onClick={() => visit('cart')}>
          <ShoppingCart/><b>{count}</b>
        </button>
      </>}
      <button className="primary" disabled={busy} onClick={() => open(user ? 'account' : 'login')}>
        <UserRound/><span>{user ? (admin ? 'Quản trị' : user.fullName.split(' ').at(-1)) : 'Đăng nhập'}</span>
      </button>
    </div>
  </div></header>
}

export function ShopFooter({ browse, navigate, open, user }) {
  return <footer><div className="wrap row spread wrap-row">
    <Brand home={() => browse()}/>
    <nav>
      <button onClick={() => browse()}>Cửa hàng</button>
      <button onClick={() => navigate('saved')}>Yêu thích</button>
      <button onClick={() => user ? navigate('orders') : open('login', { page: 'orders' })}>Đơn hàng</button>
    </nav>
    <small>© {new Date().getFullYear()} Góc Máy</small>
  </div></footer>
}
