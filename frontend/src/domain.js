export const money = value => new Intl.NumberFormat('vi-VN', {
  style: 'currency', currency: 'VND', maximumFractionDigits: 2,
}).format(value)
export const dateTime = value => new Date(value).toLocaleString('vi-VN', {
  day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit',
})

export const statuses = {
  PENDING: 'Chờ xác nhận', CONFIRMED: 'Đã xác nhận', SHIPPING: 'Đang giao',
  COMPLETED: 'Hoàn tất', CANCELLED: 'Đã hủy',
}
export function transitions(status, admin) {
  if (!admin) return status === 'PENDING' ? ['CANCELLED'] : []
  return ({
    PENDING: ['CONFIRMED', 'CANCELLED'],
    CONFIRMED: ['SHIPPING', 'CANCELLED'],
    SHIPPING: ['COMPLETED'],
  })[status] ?? []
}

export const total = lines => lines.reduce((sum, line) => sum + Math.round(line.unitPrice * 100) * line.quantity, 0) / 100
export const available = line => line.productStatus === 'ACTIVE' && line.quantity <= line.stockQuantity

export function fields(event) {
  event.preventDefault()
  return Object.fromEntries(Array.from(new FormData(event.currentTarget), ([name, value]) =>
    [name, /password/i.test(name) ? value : value.trim()]))
}
