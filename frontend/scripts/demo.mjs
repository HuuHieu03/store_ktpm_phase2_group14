// Explicit opt-in fixture for the disposable local H2 profile only.
const port = process.argv[2] || '18080'
if (!/^\d{1,5}$/.test(port)) throw Error('Chỉ nhập số cổng H2 trên máy.')
const base = 'http://127.0.0.1:' + port + '/api'
const products = [
  ['GM-HUB', 'Hub USB-C Link 5', 'Bộ chuyển đổi đa cổng nhỏ gọn, vỏ nhôm xám.', 390000, 16],
  ['GM-BUDS', 'Tai nghe không dây Air Mini', 'Tai nghe nhét tai màu trắng kèm hộp sạc.', 690000, 8],
  ['GM-DISPLAY', 'Màn hình Vision 27 inch', 'Màn hình 27 inch viền mỏng với chân đế bạc.', 3690000, 4],
  ['GM-MOUSE', 'Chuột gaming Glide Lite', 'Chuột không dây thân trắng với đèn xanh dịu.', 590000, 12],
  ['GM-SOUND', 'Loa Bluetooth Retro S2', 'Loa để bàn màu than chì, điều chỉnh âm lượng bằng núm xoay.', 1290000, 7],
  ['GM-KEY', 'Bàn phím cơ Nova 65', 'Bàn phím cơ bố cục 65% với đèn nền RGB.', 1190000, 9],
  ['GM-AURA', 'Tai nghe Aura H1', 'Tai nghe không dây chụp tai màu trắng ngọc trai, đệm tai tím nhạt và quai đeo có thể điều chỉnh.', 1490000, 18],
]
let token
async function request(path, data) {
  const response = await fetch(base + path, {
    redirect: 'error', method: data ? 'POST' : 'GET',
    headers: { 'Content-Type': 'application/json', ...(token && { Authorization: 'Bearer ' + token }) },
    body: JSON.stringify(data),
  })
  const result = response.status === 204 ? null : await response.json()
  if (!response.ok) throw Error(result?.message || 'Không thể nạp dữ liệu demo.')
  return result
}
token = (await request('/auth/login', { email: 'admin@example.com', password: 'Admin@123' })).accessToken
try {
  for (const [sku, name, description, price, stockQuantity] of products) {
    const { items } = await request('/products/search?q=' + sku)
    if (items.some(p => p.sku === sku)) continue
    await request('/products', { sku, name, description, price, stockQuantity })
    console.log('Đã thêm', name)
  }
} finally {
  await request('/auth/logout', {})
}
