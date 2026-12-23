import { createRoot } from 'react-dom/client'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { CircleCheck, LogOut, X } from 'lucide-react'
import '@fontsource/be-vietnam-pro/400.css'
import '@fontsource/be-vietnam-pro/600.css'
import '@fontsource/be-vietnam-pro/800.css'
import './style.css'
import { ShopHeader, ShopFooter } from './ShopHeader'
import { defaults, loadCatalog } from './catalog'
import { createApi } from './api'
import { fields } from './domain'
import { Modal, useData, Loading } from './ui'
import { ProductDetail, Cart, Checkout } from './Store'
import { Store } from './Catalog.jsx'
import { Products, ProductForm, Inventory } from './Admin'
import { useSales } from './FlashSale'
import { priceProduct, remaining } from './flash'
import { SaleAdmin, SaleForm } from './SaleAdmin'
import { Orders, OrderDetail } from './Orders'
import { useHumanCheck } from './HumanCheck'

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('store-token'))
  const [filters, setFilters] = useState(defaults)
  const [favorites, setFavorites] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('gm-saved'))
      return Array.isArray(saved) ? saved : []
    } catch { return [] }
  })
  const [page, setPage] = useState('home')
  const [modal, setModal] = useState(null)
  const [error, setError] = useState('')
  const [toast, notify] = useState('')
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const refresh = () => setRevision(n => n + 1)
  const open = (type, item) => { setError(''); setModal(type ? { type, item } : null) }
  const close = () => open(null)
  const navigate = next => {
    close()
    setPage(next)
    refresh()
    window.scrollTo(0, 0)
  }
  const clearSession = useCallback((message) => {
    sessionStorage.removeItem('store-token')
    setToken(null)
    setModal(null)
    setPage('home')
    setError('')
    notify(message)
  }, [])
  const api = useMemo(() => createApi(token, () => {
    if (sessionStorage.getItem('store-token') === token) clearSession('Phiên đã hết hạn. Vui lòng đăng nhập lại.')
  }), [token, clearSession])
  const profile = useData(api, token && '/users/me')
  const user = profile.data
  const admin = user?.roles.includes('ADMIN')
  const readCatalog = useCallback((_, { signal }) => loadCatalog(api, signal), [api])
  const sales = useSales(api, !!admin, revision)
  const products = useData(readCatalog, (!admin || modal?.type === 'sale') && 'catalog', revision)
  const catalog = admin ? products : { ...products,
    data: products.data?.map(p => priceProduct(p, sales.offers.get(p.id))) }
  function toggleFavorite(sku) {
    const next = favorites.includes(sku) ? favorites.filter(value => value !== sku) : [...favorites, sku]
    setFavorites(next)
    try { localStorage.setItem('gm-saved', JSON.stringify(next)) }
    catch { notify('Trình duyệt chỉ cho phép lưu trong lần truy cập này.') }
  }
  function browse(options = {}) {
    setFilters({ ...defaults, ...options })
    if (page !== 'home') navigate('home')
    else { close(); window.scrollTo(0, 0) }
  }
  const cart = useData(api, user && !admin && '/cart', revision + ':' + sales.signature)
  const count = cart.data?.reduce((n, line) => n + line.quantity, 0) ?? 0

  useEffect(() => {
    if (!toast) return
    const timer = setTimeout(() => notify(''), 3800)
    return () => clearTimeout(timer)
  }, [toast])

  async function run(task) {
    if (busy) return
    setBusy(true)
    setError('')
    try { await task() }
    catch (e) { setError(e.message) }
    finally { setBusy(false) }
  }
  function authenticate(event, human) {
    const body = fields(event)
    run(async () => {
      const auth = await api('/auth/' + modal.type, { method: 'POST', body, human })
      sessionStorage.setItem('store-token', auth.accessToken)
      setToken(auth.accessToken)
      const destination = auth.role === 'CUSTOMER' ? modal.item : null
      navigate(destination?.page ?? 'home')
      if (destination?.product) open('detail', destination.product)
      notify(auth.role === 'ADMIN' ? 'Đã vào trang quản trị' : 'Đăng nhập thành công')
    })
  }
  function logout(all = false) {
    run(async () => {
      try {
        await api('/auth/logout' + (all ? '-all' : ''), { method: 'POST' })
        clearSession(all ? 'Đã đăng xuất mọi thiết bị' : 'Đã đăng xuất')
      } catch {
        clearSession('Đã xóa phiên trên tab này. Máy chủ chưa xác nhận đăng xuất.')
      }
    })
  }
  function add(item, quantity = 1) {
    if (!user) return open('login', { product: { ...item, quantity } })
    run(async () => {
      const lines = await api('/cart')
      const existing = lines.find(line => line.productId === item.id)?.quantity ?? 0
      if (item.flashSale && existing + quantity > remaining(item.flashSale))
        throw new Error('Chỉ còn ' + remaining(item.flashSale) + ' suất Flash Sale. Trong giỏ đã có ' + existing + ' sản phẩm.')
      await api('/cart/items/' + item.id, { method: 'PUT', body: { quantity: existing + quantity } })
      close()
      refresh()
      notify('Đã thêm vào giỏ hàng')
    })
  }
  const ctx = { sales, browse, page, filters, setFilters, catalog, favorites, toggleFavorite, api, admin, user, cart, busy, run, open, close, notify, revision, refresh, navigate, add }
  const Panel = { login: Auth, register: Auth, account: Account, detail: ProductDetail,
    checkout: Checkout, sale: SaleForm, edit: ProductForm, inventory: Inventory, order: OrderDetail }[modal?.type]
  const errorBox = error && <p className="error" role="alert">{error}</p>

  return <>
    <ShopHeader {...ctx} count={count}/>
    <main className="wrap">
      {!modal && errorBox}
      {token && !user ? <><Loading result={profile}/>{profile.error &&
        <button onClick={() => clearSession('Đã xóa phiên trên tab này')}>Quay về cửa hàng</button>}</>
        : page === 'orders' ? <Orders {...ctx}/>
        : page === 'cart' ? <Cart {...ctx}/>
        : admin && page === 'sales' ? <SaleAdmin {...ctx}/>
        : admin ? <Products {...ctx}/> : <Store {...ctx}/>}
    </main>
    {!admin && <ShopFooter {...ctx}/>}
    {Panel && (!token || user) && <Panel key={modal.type} {...ctx} item={modal.item} type={modal.type}
      errorBox={errorBox} authenticate={authenticate} logout={logout} clearSession={clearSession}/>}
    {toast && !modal && <div className="toast" role="status"><CircleCheck/>{toast}
      {toast === 'Đã thêm vào giỏ hàng' && <button className="toast-link" onClick={() => { notify(''); navigate('cart') }}>Xem giỏ</button>}
      <button className="icon" aria-label="Ẩn thông báo" onClick={() => notify('')}><X/></button>
    </div>}
  </>
}

function Auth({ type, item, open, authenticate, errorBox, ...ctx }) {
  const register = type === 'register'
  const title = register ? 'Tạo tài khoản' : 'Đăng nhập'
  const human = useHumanCheck(type, ctx.busy)
  return <Modal {...ctx} title={title}>
    <form onSubmit={event => authenticate(event, human.token)}>
      {register && <label>Họ tên<input name="fullName" required autoComplete="name" maxLength="120"/></label>}
      <label>Email<input type="email" name="email" required autoComplete="email" maxLength="190"/></label>
      <label>Mật khẩu<input name="password" type="password" autoComplete={register ? 'new-password' : 'current-password'}
        required minLength="8" maxLength="72" placeholder="Tối thiểu 8 ký tự"/></label>
      {human.view}
      {errorBox}
      <button disabled={ctx.busy || human.wait} className="primary">{title}</button>
    </form>
    <button className="link" disabled={ctx.busy} onClick={() => open(register ? 'login' : 'register', item)}>
      {register ? 'Đã có tài khoản? Đăng nhập' : 'Chưa có tài khoản? Đăng ký'}
    </button>
  </Modal>
}

function Account({ user, logout, run, api, clearSession, errorBox, ...ctx }) {
  function change(event) {
    const body = fields(event)
    run(async () => {
      await api('/users/me/password', { method: 'POST', body })
      clearSession('Đã đổi mật khẩu. Hãy đăng nhập lại.')
    })
  }
  return <Modal {...ctx} title="Tài khoản">
    <div><strong>{user.fullName}</strong><p>{user.email}</p></div>
    <details><summary>Đổi mật khẩu</summary>
      <form onSubmit={change}>
        <label>Mật khẩu hiện tại<input required name="currentPassword" type="password" autoComplete="current-password"/></label>
        <label>Mật khẩu mới<input required name="newPassword" type="password" autoComplete="new-password"
          minLength="12" maxLength="72"/></label>
        <small>12–72 ký tự, gồm chữ hoa, chữ thường, số và ký tự đặc biệt.</small>
        <button className="primary" disabled={ctx.busy}>Lưu mật khẩu mới</button>
      </form>
    </details>
    {errorBox}
    <div className="row wrap-row">
      <button disabled={ctx.busy} onClick={() => logout()}><LogOut/> Đăng xuất</button>
      <button disabled={ctx.busy} onClick={() => logout(true)}>Đăng xuất mọi thiết bị</button>
    </div>
  </Modal>
}

createRoot(document.getElementById('root')).render(<App/>)
