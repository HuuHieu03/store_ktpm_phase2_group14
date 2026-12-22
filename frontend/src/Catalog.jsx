import { useState } from 'react'
import { ArrowRight, ArrowUpDown, Cable, Check, ChevronLeft, ChevronRight, Headphones,
  Heart, Keyboard, LayoutGrid, Monitor, Mouse, SearchX, ShoppingCart, SlidersHorizontal, Speaker, X } from 'lucide-react'
import { categories, categoryOf, defaults, selectProducts } from './catalog'
import { SaleShelf, Percent } from './FlashSale'
import Art from './Art'
import { money } from './domain'
import { Loading, Modal, Pager } from './ui'

const icons = [LayoutGrid, Keyboard, Mouse, Headphones, Speaker, Monitor, Cable]
const slides = [
  { sku: 'GM-AURA', category: 3, label: 'Tai nghe không dây', title: 'Tai nghe Aura H1', sub: 'Đắm chìm trong từng giai điệu.' },
  { sku: 'GM-KEY', category: 1, label: 'Bàn phím cơ', title: 'Nova 65', sub: 'Gọn góc máy, rực sắc màu.' },
  { sku: 'GM-MOUSE', category: 2, label: 'Chuột gaming', title: 'Glide Lite', sub: 'Lướt nhẹ qua từng chuyển động.' },
]

function Showcase({ items, open, filter }) {
  const [index, setIndex] = useState(0)
  const promos = slides.map((slide, i) => {
    const product = items.find(p => p.sku === slide.sku) ?? (i !== 0 && items.find(p => categoryOf(p) === slide.category))
    if (!product) return null
    return { ...slide, product, i }
  }).filter(Boolean)
  if (!promos.length) return null
  const current = index % promos.length
  const { i, product, label, sub, sku, title, category } = promos[current]
  const exact = product.sku === sku
  return <section className={'hero slide-' + i} aria-label="Bộ sưu tập nổi bật">
    {i !== 0 && <Art sku={product.sku}/>}
    <div className="hero-copy" key={i}>
      <div className="eyebrow"><span/>{exact ? label : 'Bộ sưu tập'}</div>
      <h1>{exact ? (i === 0 && product.name.length < 24 ? product.name : title) : categories[category]}</h1>
      <p>{exact ? sub : 'Lựa chọn cho góc làm việc của bạn.'}</p>
      <button onClick={() => exact ? open('detail', product) : filter({ category })}>
        Khám phá ngay <ArrowRight/>
      </button>
    </div>
    {promos.length > 1 && <>
      <div className="dots">{promos.map((promo, n) => <button key={promo.sku} aria-label={'Banner ' + (n + 1)}
        aria-pressed={current === n} onClick={() => setIndex(n)}/>)}</div>
      <div className="arrows row">
        <button aria-label="Banner trước" onClick={() => setIndex((current + promos.length - 1) % promos.length)}><ChevronLeft/></button>
        <button aria-label="Banner sau" onClick={() => setIndex((current + 1) % promos.length)}><ChevronRight/></button>
      </div>
    </>}
  </section>
}

export function Favorite({ product, favorites, toggleFavorite }) {
  const active = favorites.includes(product.sku)
  return <button className="favorite" title={active ? 'Bỏ yêu thích' : 'Thêm vào yêu thích'}
    aria-label={'Yêu thích ' + product.name} aria-pressed={active}
    onClick={() => toggleFavorite(product.sku)}><Heart fill={active ? 'currentColor' : 'none'}/></button>
}

function Filters({ filters, close, apply }) {
  const [error, setError] = useState('')
  function submit(event) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const min = values.get('min')
    const max = values.get('max')
    if (max && +min > +max) return setError('Giá tối đa cần lớn hơn hoặc bằng giá tối thiểu.')
    apply({ min, max, stock: values.has('stock') })
    close()
  }
  return <Modal title="Bộ lọc sản phẩm" close={close}>
    <form onSubmit={submit}>
      <div className="range">
        <label>Giá từ (₫)<input type="number" min="0" name="min" placeholder="0" defaultValue={filters.min}/></label>
        <label>Đến (₫)<input type="number" min="0" name="max" placeholder="Không giới hạn" defaultValue={filters.max}/></label>
      </div>
      <label className="check"><input type="checkbox" name="stock" defaultChecked={filters.stock}/>Chỉ hiện sản phẩm còn hàng</label>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="row wrap-row">
        <button type="button" onClick={() => { apply({ min: '', max: '', stock: false }); close() }}>Đặt lại</button>
        <button className="primary">Áp dụng</button>
      </div>
    </form>
  </Modal>
}

export function Store({ sales, catalog, page, filters, setFilters, browse, open, busy, add, favorites, toggleFavorite }) {
  const [filterOpen, setFilterOpen] = useState(false)
  const [savedFilters, setSavedFilters] = useState(defaults)
  const saved = page === 'saved'
  const options = saved ? savedFilters : filters
  const { category, query, stock, min, max, sort } = options
  const hasFilters = Boolean(min || max || stock)
  const filter = changes => {
    const update = saved ? setSavedFilters : setFilters
    update({ ...options, page: 0, ...changes })
  }
  if (!catalog.data) return <Loading result={catalog}/>
  const items = saved ? catalog.data.filter(p => favorites.includes(p.sku)) : catalog.data
  const rows = selectProducts(items, options)
  const perPage = 12
  const totalPages = Math.ceil(rows.length / perPage)
  const activePage = Math.max(0, Math.min(options.page, totalPages - 1))
  const visible = rows.slice(activePage * perPage, (activePage + 1) * perPage)
  const reset = () => { if (saved) setSavedFilters(defaults); else browse() }
  const title = saved ? 'Sản phẩm yêu thích' : query ? 'Kết quả cho “' + query + '”'
    : category ? categories[category] : 'Tất cả sản phẩm'
  return <>
    {!saved && !query && !category && !hasFilters && !activePage &&
      <Showcase items={items} open={open} filter={filter}/>}
    {!saved && <div className="categories" aria-label="Danh mục sản phẩm">
      {categories.map((name, n) => {
        const Icon = icons[n]
        if (n && !items.some(item => categoryOf(item) === n)) return null
        return <button key={name} aria-pressed={category === n} onClick={() => filter({ category: n, query: '' })}>
          <Icon/>{name}
        </button>
      })}
    </div>}
    {!saved && !query && !category && !hasFilters && !activePage && <SaleShelf sales={sales} open={open}/>}
    <section id="catalog">
      <div className="toolbar catalog-toolbar">
        <h2>{title}<span className="count">{rows.length}</span></h2>
        <div className="row catalog-controls">
          <button className={hasFilters ? 'selected' : ''} onClick={() => setFilterOpen(true)}><SlidersHorizontal/>Bộ lọc</button>
          <div className="sort"><ArrowUpDown/><select aria-label="Sắp xếp" value={sort} onChange={e => filter({ sort: e.target.value })}>
            <option value="default">Mới nhất</option>
            <option value="asc">Giá tăng dần</option>
            <option value="desc">Giá giảm dần</option>
            <option value="name">Tên A – Z</option>
          </select></div>
        </div>
      </div>
      {hasFilters && <div className="chips row wrap-row">
        {(min || max) && <button onClick={() => filter({ min: '', max: '' })}>{min && 'Từ ' + money(min)} {max && 'đến ' + money(max)} <X/></button>}
        {stock && <button onClick={() => filter({ stock: false })}>Còn hàng <X/></button>}
      </div>}
      {!rows.length && <div className="empty">
        {saved && !items.length ? <Heart/> : <SearchX/>}
        <h3>{saved && !items.length ? 'Bạn chưa lưu sản phẩm nào' : 'Không tìm thấy sản phẩm phù hợp'}</h3>
        <p>{saved && !items.length ? 'Nhấn vào trái tim trên sản phẩm để xem lại ở đây.' : 'Thử một từ khóa khác hoặc bỏ bớt bộ lọc.'}</p>
        <button className="primary" onClick={saved && items.length ? reset : () => browse()}>
          {saved && items.length ? 'Xóa bộ lọc' : 'Về cửa hàng'}<ArrowRight/></button>
      </div>}
      <div className="grid">
        {visible.map(p => <article className="card" key={p.id}>
          {p.flashSale && <Percent sale={p.flashSale}/>}
          <Favorite product={p} favorites={favorites} toggleFavorite={toggleFavorite}/>
          <button className="picture" aria-label={'Xem ' + p.name} onClick={() => open('detail', p)}><Art sku={p.sku}/></button>
          <div className="info">
            <small>{categories[categoryOf(p)]}</small>
            <button className="name" onClick={() => open('detail', p)}>{p.name}</button>
            <div className="row spread price">
              <div>{p.flashSale && <del>{money(p.flashSale.originalPrice)}</del>}
                <strong>{money(p.price)}</strong>
                <span className={p.stockQuantity ? 'stock' : 'sold'}>{p.stockQuantity ? <><Check/>Còn hàng</> : 'Hết hàng'}</span>
              </div>
              <button className="accent" disabled={busy || !p.stockQuantity} onClick={() => add(p)}
                aria-label={'Thêm ' + p.name + ' vào giỏ'} title="Thêm vào giỏ"><ShoppingCart/></button>
            </div>
          </div>
        </article>)}
      </div>
      <Pager data={{ page: activePage, totalPages }} change={n => {
        filter({ page: n })
        window.scrollTo(0, 0)
      }}/>
    </section>
    {filterOpen && <Filters filters={options} close={() => setFilterOpen(false)} apply={filter}/>}
  </>
}
