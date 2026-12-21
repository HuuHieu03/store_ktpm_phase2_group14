import { Package } from 'lucide-react'
import { artwork } from './catalog'

export default function Art({ sku }) {
  const tile = artwork[sku]?.[0]
  return <div aria-hidden="true" className="art">
    {tile == null ? <Package strokeWidth={1.25}/> :
      <div className="product-image" style={{ backgroundPosition: (tile % 3) * 50 + '% ' + Math.floor(tile / 3) * 50 + '%' }}/>}
  </div>
}
