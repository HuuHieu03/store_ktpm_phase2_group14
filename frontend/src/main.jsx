import { createRoot } from 'react-dom/client'
import { useState } from 'react'
import '@fontsource/be-vietnam-pro/400.css'
import '@fontsource/be-vietnam-pro/600.css'
import '@fontsource/be-vietnam-pro/800.css'
import './style.css'
import { ShopHeader, ShopFooter } from './ShopHeader'
import { defaults, loadCatalog } from './catalog'
import { createApi } from './api'
import { useData } from './ui'
import { ProductDetail } from './Store'
import { Store } from './Catalog.jsx'

const api = createApi()
const readCatalog = (_, { signal }) => loadCatalog(api, signal)

function App() {
  const [filters, setFilters] = useState(defaults)
  const [favorites, setFavorites] = useState(() => {
    try {
      const saved = JSON.parse(localStorage.getItem('gm-saved'))
      return Array.isArray(saved) ? saved : []
    } catch { return [] }
  })
  const [page, setPage] = useState('home')
  const [modal, setModal] = useState(null)
  const catalog = useData(readCatalog, 'catalog')
  const close = () => setModal(null)
  const open = (type, item) => setModal({ type, item })
  function navigate(next) {
    close()
    setPage(next)
    window.scrollTo(0, 0)
  }
  function toggleFavorite(sku) {
    const next = favorites.includes(sku) ? favorites.filter(value => value !== sku) : [...favorites, sku]
    setFavorites(next)
    try { localStorage.setItem('gm-saved', JSON.stringify(next)) }
    catch { /* Keep the in-memory selection. */ }
  }
  function browse(options = {}) {
    setFilters({ ...defaults, ...options })
    if (page !== 'home') navigate('home')
    else { close(); window.scrollTo(0, 0) }
  }
  const ctx = { browse, page, filters, setFilters, catalog, favorites, toggleFavorite, api, open, close, navigate }
  return <>
    <ShopHeader {...ctx}/>
    <main className="wrap"><Store {...ctx}/></main>
    <ShopFooter {...ctx}/>
    {modal && <ProductDetail {...ctx} item={modal.item}/>}
  </>
}

createRoot(document.getElementById('root')).render(<App/>)
