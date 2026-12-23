export function createApi(token, onExpired) {
  return async (path, { method = 'GET', body, key, human, signal } = {}) => {
    const headers = { Accept: 'application/json' }
    if (token) headers.Authorization = 'Bearer ' + token
    if (body) headers['Content-Type'] = 'application/json'
    if (key) headers['Idempotency-Key'] = key
    if (human) headers['X-Turnstile-Token'] = human
    let response
    try {
      response = await fetch('/api' + path, {
        headers, method, body: JSON.stringify(body),
        signal: AbortSignal.any([AbortSignal.timeout(20000), ...(signal ? [signal] : [])]),
      })
    } catch (error) {
      if (signal?.aborted) throw error
      throw new Error(key ? 'Chưa xác nhận được đơn. Hãy thử lại với cùng thông tin hoặc kiểm tra Đơn hàng.'
        : 'Không kết nối được máy chủ. Vui lòng thử lại.')
    }
    const data = response.status === 204 ? null : await response.json().catch(() => null)
    if (!response.ok) {
      if (token && response.status === 401 && path !== '/users/me/password') onExpired()
      const message = data?.message || (response.status >= 500
        ? 'Máy chủ chưa sẵn sàng. Vui lòng thử lại.' : 'Yêu cầu không thành công.')
      throw Object.assign(new Error(message), { code: data?.code, status: response.status })
    }
    return data
  }
}

export function productPath(query, page) {
  const params = new URLSearchParams({ page, size: 8 })
  if (query.trim()) params.set('q', query.trim())
  return '/products' + (params.has('q') ? '/search' : '') + '?' + params
}

export function orderPath(admin, code, status, page) {
  const params = new URLSearchParams({ page, size: 10 })
  if (code.trim()) params.set('code', code.trim())
  if (status) params.set('status', status)
  return (admin ? '/admin/orders' : '/orders/me') + '/search?' + params
}

// One attempt per unchanged checkout form, including retries after a lost response.
export function checkoutAttempt() {
  let previous, key
  return (body) => {
    const fingerprint = JSON.stringify(body)
    if (fingerprint !== previous) {
      key = crypto.randomUUID()
      previous = fingerprint
    }
    return key
  }
}
