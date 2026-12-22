import assert from 'node:assert/strict'
import test from 'node:test'
import { checkoutAttempt, createApi, orderPath, productPath } from '../src/api.js'
import { available, total, transitions } from '../src/domain.js'

test('Tính tổng theo số lượng, làm tròn từng đơn giá tới hai chữ số thập phân', () => {
  assert.equal(total([{ quantity: 3, unitPrice: 0.1 }, { quantity: 2, unitPrice: 450000 }]), 900000.3)
  assert.equal(total([]), 0)
})

test('Không đặt hàng khi vượt tồn kho hoặc sản phẩm ngừng bán', () => {
  const line = { productStatus: 'ACTIVE', stockQuantity: 2, quantity: 2 }
  assert.equal(available(line), true)
  assert.equal(available({ ...line, quantity: 3 }), false)
  assert.equal(available({ ...line, productStatus: 'INACTIVE' }), false)
})

test('Khách hàng chỉ được hủy khi đơn đang chờ xác nhận', () => {
  assert.deepEqual(transitions('PENDING', false), ['CANCELLED'])
  for (const status of ['CONFIRMED', 'SHIPPING', 'COMPLETED', 'CANCELLED'])
    assert.deepEqual(transitions(status, false), [])
})

test('Quản trị tuân thủ vòng đời đơn trên backend', () => {
  assert.deepEqual(transitions('PENDING', true), ['CONFIRMED', 'CANCELLED'])
  assert.deepEqual(transitions('CONFIRMED', true), ['SHIPPING', 'CANCELLED'])
  assert.deepEqual(transitions('SHIPPING', true), ['COMPLETED'])
  assert.deepEqual(transitions('COMPLETED', true), [])
  assert.deepEqual(transitions('CANCELLED', true), [])
})

test('Từ khóa có dấu và ký tự đặc biệt được mã hóa, trang bắt đầu từ 0', () => {
  assert.equal(productPath('  ', 0), '/products?page=0&size=8')
  const path = new URL(productPath(' bàn & chuột ', 1), 'http://localhost')
  assert.equal(path.pathname, '/products/search')
  assert.equal(path.searchParams.get('q'), 'bàn & chuột')
  assert.equal(path.searchParams.get('page'), '1')
})

test('Tách URL đơn cá nhân và quản trị, bỏ bộ lọc rỗng', () => {
  assert.equal(orderPath(false, '', '', 0), '/orders/me/search?page=0&size=10')
  assert.equal(orderPath(true, ' ORD-1 ', 'PENDING', 1), '/admin/orders/search?page=1&size=10&code=ORD-1&status=PENDING')
})

test('Dùng lại khóa khi thử lại, tạo khóa khác khi đổi địa chỉ hoặc mở lần đặt mới', () => {
  const attempt = checkoutAttempt()
  const address = { shippingAddress: 'A' }
  const key = attempt(address)
  assert.equal(attempt({ ...address }), key)
  assert.notEqual(attempt({ shippingAddress: 'B' }), key)
  assert.notEqual(checkoutAttempt()(address), key)
})

test('Gửi JWT và khóa đặt hàng, đọc phản hồi không có nội dung', async t => {
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, '/api/cart/checkout')
    assert.equal(options.headers.Authorization, 'Bearer demo')
    assert.equal(options.headers['Idempotency-Key'], 'key-1')
    assert.equal(options.method, 'POST')
    return new Response(null, { status: 204 })
  })
  assert.equal(await createApi('demo')('/cart/checkout', { method: 'POST', key: 'key-1' }), null)
})

test('Phân biệt phiên hết hạn và nhập sai mật khẩu cũ', async t => {
  let expired = 0
  const api = createApi('demo', () => expired++)
  t.mock.method(globalThis, 'fetch', async () => Response.json({ message: 'Lỗi' }, { status: 401 }))
  await assert.rejects(api('/users/me/password'), { status: 401 })
  assert.equal(expired, 0)
  await assert.rejects(api('/cart'), { status: 401 })
  assert.equal(expired, 1)
})
