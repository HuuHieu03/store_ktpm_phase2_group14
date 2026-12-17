import { createRoot } from 'react-dom/client'
import '@fontsource/be-vietnam-pro/400.css'
import '@fontsource/be-vietnam-pro/600.css'
import '@fontsource/be-vietnam-pro/800.css'
import './style.css'
import { createApi } from './api'
import { loadCatalog } from './catalog'
import { money } from './domain'
import { Loading, useData } from './ui'
import Art from './Art'

const api = createApi()
const readCatalog = (_, { signal }) => loadCatalog(api, signal)

function App() {
  const catalog = useData(readCatalog, 'catalog')
  return <main className="wrap">
    <div className="toolbar"><h1>Góc Máy</h1></div>
    {!catalog.data ? <Loading result={catalog}/> : <section className="panel">
      {catalog.data.map(p => <div className="list-row" key={p.id}>
        <Art sku={p.sku}/><strong className="grow">{p.name}</strong>
        <span>{p.stockQuantity ? "Còn hàng" : "Hết hàng"}</span><strong>{money(p.price)}</strong>
      </div>)}
    </section>}
  </main>
}

createRoot(document.getElementById('root')).render(<App/>)
