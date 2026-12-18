import test from 'node:test'
import assert from 'node:assert/strict'
import { categories, categoryOf, loadCatalog, selectProducts } from '../src/catalog.js'

const keyboard = { id: 1, sku: 'KB-001', name: 'Bàn phím cơ', stockQuantity: 3, price: 890000 }
const mouse = { id: 2, sku: 'MS-001', name: 'Chuột không dây', stockQuantity: 0, price: 450000 }
const newProduct = { id: 3, sku: 'CUSTOM', name: 'Bàn phím đỏ', stockQuantity: 4, price: 680000 }
const items = [keyboard, mouse, newProduct]

test('Gợi ý tìm kiếm bỏ dấu tiếng Việt, nhận cả SKU và từng từ', () => {
  assert.deepEqual(selectProducts(items, { query: '  do   ban ' }), [newProduct])
  assert.deepEqual(selectProducts(items, { query: 'ms-001' }), [mouse])
  assert.deepEqual(selectProducts(items, { query: 'chuot' }), [mouse])
})

test('Sản phẩm ngoài bộ mẫu được xếp danh mục theo tên', () => {
  assert.equal(categories[categoryOf(newProduct)], 'Bàn phím')
  assert.equal(categories[categoryOf({ name: 'Giá đỡ', sku: 'ANY' })], 'Phụ kiện')
  assert.deepEqual(selectProducts(items, { category: 1 }), [keyboard, newProduct])
})

test('Kết hợp khoảng giá, còn hàng và sắp xếp, giữ cả hai đầu khoảng', () => {
  assert.deepEqual(selectProducts(items, { stock: true, min: '680000', max: '890000', sort: 'asc' }),
    [newProduct, keyboard])
  assert.deepEqual(selectProducts(items, { stock: true, max: '650000' }), [])
  assert.deepEqual(selectProducts(items, { sort: 'desc' }), [keyboard, newProduct, mouse])
  assert.deepEqual(items.map(p => p.id), [1, 2, 3])
})

test('Lấy hết các trang trước khi lọc, không lặp sản phẩm trùng ID', async () => {
  const signal = new AbortController().signal
  const api = async (path, options) => {
    assert.equal(options.signal, signal)
    const page = Number(new URL(path, 'http://localhost').searchParams.get('page'))
    return { totalPages: 2, items: page ? [mouse, newProduct] : [keyboard, mouse] }
  }
  const loaded = await loadCatalog(api, signal)
  assert.deepEqual(loaded, items)
  assert.deepEqual(selectProducts(loaded, { sort: 'asc' }), [mouse, newProduct, keyboard])
})
