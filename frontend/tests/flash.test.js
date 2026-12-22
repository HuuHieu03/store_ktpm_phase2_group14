import { test } from 'node:test'
import assert from 'node:assert/strict'
import { priceProduct, remaining, saleStatus, discount, timeLeft, localInput } from '../src/flash.js'
import { selectProducts } from '../src/catalog.js'

const start = Date.parse('2026-11-22T13:00:00Z')
const sale = {
  productActive: true, startsAt: new Date(start).toISOString(), endsAt: new Date(start + 60000).toISOString(),
  quota: 5, sold: 3, stockQuantity: 8, originalPrice: 100000, salePrice: 70000,
}

test('sale has an inclusive start and exclusive end', () => {
  assert.equal(saleStatus(sale, start - 1), 'Sắp diễn ra')
  assert.equal(saleStatus(sale, start), 'Đang diễn ra')
  assert.equal(saleStatus(sale, start + 60000), 'Đã kết thúc')
  assert.equal(saleStatus({ ...sale, stopped: true }, start), 'Đã dừng')
  assert.equal(saleStatus({ ...sale, sold: 5 }, start), 'Hết suất')
  assert.equal(saleStatus({ ...sale, stockQuantity: 0 }, start), 'Hết hàng')
  assert.equal(saleStatus({ ...sale, originalPrice: 65000 }, start), 'Giá gốc đã giảm')
})

test('catalog sorts and filters by sale price without changing admin prices or stock', () => {
  const product = { price: 100000, stockQuantity: 8, sku: 'A', name: 'A' }
  const deal = priceProduct(product, sale)
  const items = [deal, { price: 80000, sku: 'B', name: 'B' }]
  assert.equal(deal.stockQuantity, 2)
  assert.equal(remaining({ ...sale, stockQuantity: 1 }), 1)
  assert.equal(product.price, 100000)
  assert.equal(priceProduct(product, null), product)
  assert.equal(selectProducts(items, { sort: 'asc' })[0], deal)
  assert.deepEqual(selectProducts(items, { max: 75000 }), [deal])
  assert.equal(discount(product.price, deal.price), 30)
})

test('local minute input and countdown stay valid past midnight', () => {
  assert.equal(new Date(localInput(start)).getTime(), start)
  assert.equal(timeLeft(90061000), '25:01:01')
  assert.equal(timeLeft(1), '00:00:01')
  assert.equal(timeLeft(-1), '00:00:00')
})
