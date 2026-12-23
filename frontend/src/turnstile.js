const SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit'
let key, script

// Served by Nginx (docker/nginx/site.conf). Without it the check is off; a server that wants one says so itself.
export function humanCheckKey(get = fetch) {
  key ??= get('/config.json').then(response => response.ok ? response.json() : {})
    .then(config => config.turnstileSiteKey || '').catch(() => { key = undefined; return '' })
  return key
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
