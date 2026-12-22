export const remaining = sale => Math.max(0, Math.min(sale.stockQuantity, sale.quota - sale.sold))

export function saleStatus(sale, now) {
  if (sale.stopped) return 'Đã dừng'
  if (now >= Date.parse(sale.endsAt)) return 'Đã kết thúc'
  if (!sale.productActive) return 'Ngừng bán'
  if (sale.originalPrice <= sale.salePrice) return 'Giá gốc đã giảm'
  if (sale.sold >= sale.quota) return 'Hết suất'
  if (!sale.stockQuantity) return 'Hết hàng'
  return now < Date.parse(sale.startsAt) ? 'Sắp diễn ra' : 'Đang diễn ra'
}

export function priceProduct(product, sale) {
  if (!sale || !product || product.price <= sale.salePrice) return product
  return { ...product, price: sale.salePrice, stockQuantity: Math.min(product.stockQuantity, remaining(sale)), flashSale: sale }
}

export function discount(original, price) {
  return Math.floor((1 - price / original) * 100 + 1e-8)
}

export function timeLeft(ms) {
  const seconds = Math.max(0, Math.ceil(ms / 1000))
  return [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
    .map(n => String(n).padStart(2, '0')).join(':')
}

export function localInput(time) {
  const date = new Date(time)
  return new Date(time - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
