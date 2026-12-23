import test from 'node:test'
import assert from 'node:assert/strict'
import { humanCheckKey, humanCheckMessage, loadTurnstile } from '../src/turnstile.js'
import { createApi } from '../src/api.js'

test('a page without config.json has no human check, and asks again next time', async () => {
  assert.equal(await humanCheckKey(async () => { throw new Error('offline') }), '')
  assert.equal(await humanCheckKey(async () => ({ ok: true, json: async () => ({ turnstileSiteKey: 'site' }) })), 'site')
  assert.equal(await humanCheckKey(async () => { throw new Error('must be remembered') }), 'site')
})

test('a script that failed to load is loaded again on retry', async () => {
  const tags = [], window = {}
  const page = { defaultView: window, head: { append: tag => tags.push(tag) }, createElement: () => ({ remove() {} }) }
  const first = loadTurnstile(page)
  tags[0].onerror()
  await assert.rejects(first)
  const second = loadTurnstile(page)
  window.turnstile = { render() {} }
  tags[1].onload()
  assert.equal(await second, window.turnstile)
})

test('each failure says whose problem it is and keeps the code', () => {
  assert.match(humanCheckMessage('600010'), /Chrome hay Edge.*600010/)
  assert.match(humanCheckMessage(300030), /Chrome hay Edge/)
  assert.match(humanCheckMessage('110200'), /quản trị viên.*110200/)
  assert.match(humanCheckMessage('110600'), /giờ trên máy/)
  assert.match(humanCheckMessage('200500'), /kiểm tra mạng.*200500/)
  assert.equal(humanCheckMessage(), 'Chưa tải được phần xác minh. Hãy kiểm tra mạng hoặc trình chặn quảng cáo.')
})

test('the proof goes out as a header only when there is one', async () => {
  const sent = []
  const original = globalThis.fetch
  globalThis.fetch = async (_, options) => { sent.push(options.headers); return { ok: true, status: 204 } }
  try {
    await createApi(null)('/auth/login', { method: 'POST', body: {}, human: 'proof' })
    await createApi(null)('/auth/login', { method: 'POST', body: {} })
  } finally { globalThis.fetch = original }
  assert.equal(sent[0]['X-Turnstile-Token'], 'proof')
  assert.ok(!('X-Turnstile-Token' in sent[1]))
})
