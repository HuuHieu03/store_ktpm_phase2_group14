export const categories = ['Tất cả', 'Bàn phím', 'Chuột', 'Tai nghe', 'Loa', 'Màn hình', 'Phụ kiện']

// Tile index in the 3×3 product contact sheet and category index.
export const artwork = {
  'MS-001': [0, 2], 'KB-001': [1, 1], 'GM-AURA': [2, 3],
  'GM-SOUND': [3, 4], 'GM-DISPLAY': [4, 5], 'GM-BUDS': [5, 3],
  'GM-HUB': [6, 6], 'GM-KEY': [7, 1], 'GM-MOUSE': [8, 2],
}

const normalize = text => text.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '').replaceAll('đ', 'd').trim()
export function categoryOf(product) {
  if (Object.hasOwn(artwork, product.sku)) return artwork[product.sku][1]
  const name = normalize(product.name)
  const index = [/\b(ban phim|keyboard)\b/, /\b(chuot|mouse)\b/, /\b(tai nghe|headphones?|earbuds?)\b/,
    /\b(loa|speaker)\b/, /\b(man hinh|monitor)\b/].findIndex(pattern => pattern.test(name))
  return index === -1 ? 6 : index + 1
}

export const defaults = { query: '', category: 0, stock: false, min: '', max: '', sort: 'default', page: 0 }

export function selectProducts(products, filters) {
  const { query, category, min, max, stock, sort } = { ...defaults, ...filters }
  const words = normalize(query).split(/\s+/)
  const result = products.filter(item => {
    const text = normalize(item.name + ' ' + item.sku)
    return (!category || categoryOf(item) === category) &&
      (!stock || item.stockQuantity > 0) &&
      (min === '' || item.price >= Number(min)) && (max === '' || item.price <= Number(max)) &&
      words.every(word => text.includes(word))
  })
  if (sort === 'asc') result.sort((a, b) => a.price - b.price)
  if (sort === 'desc') result.sort((a, b) => b.price - a.price)
  if (sort === 'name') result.sort((a, b) => a.name.localeCompare(b.name, 'vi'))
  return result
}

// The API has no global price sorting or category filter. Read all pages
// for this small shop before applying storefront filters and pagination.
export async function loadCatalog(api, signal) {
  const rows = new Map()
  let page = 0
  do {
    const data = await api('/products?page=' + page + '&size=100', { signal })
    for (const product of data.items) rows.set(product.id, product)
    page++
    if (page >= data.totalPages || !data.items.length) break
  } while (!signal.aborted)
  return [...rows.values()]
}
