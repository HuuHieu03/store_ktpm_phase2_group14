const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
let key, script

// Served by Nginx (docker/nginx/site.conf). Without it the check is off; a server that wants one says so itself.
export function humanCheckKey(get = fetch) {
  key ??= get('/config.json').then(response => response.ok ? response.json() : {})
    .then(config => config.turnstileSiteKey || '').catch(() => { key = undefined; return '' })
  return key
}

// Codes: https://developers.cloudflare.com/turnstile/troubleshooting/client-side-errors/error-codes/
export function humanCheckMessage(code) {
  const text = String(code ?? '')
  const say = message => `${message}${text && ` (mã ${text})`}`
  if (/^[36]00/.test(text)) return say('Cloudflare chưa xác nhận được trình duyệt này. Hãy thử lại, hoặc mở trang bằng Chrome hay Edge.')
  if (/^(1101|1102|4000)/.test(text)) return say('Phần xác minh của cửa hàng đang cài đặt sai. Vui lòng báo quản trị viên.')
  if (/^(1106|2001)/.test(text)) return say('Xác minh quá lâu. Hãy kiểm tra giờ trên máy rồi thử lại.')
  return say('Chưa tải được phần xác minh. Hãy kiểm tra mạng hoặc trình chặn quảng cáo.')
}

export function loadTurnstile(page = document) {
  if (page.defaultView?.turnstile) return Promise.resolve(page.defaultView.turnstile)
  script ??= new Promise((resolve, reject) => {
    const tag = page.createElement('script')
    tag.src = SCRIPT
    tag.onload = () => page.defaultView.turnstile ? resolve(page.defaultView.turnstile) : tag.onerror()
    // Forget the failure, so that "try again" really loads it again.
    tag.onerror = () => { script = undefined; tag.remove(); reject(new Error('Turnstile was not loaded')) }
    page.head.append(tag)
  })
  return script
}
