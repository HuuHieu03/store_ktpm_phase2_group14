import { useEffect, useRef, useState } from 'react'
import { humanCheckKey, loadTurnstile } from './turnstile'

/**
 * Cloudflare's "are you a person" box. Off (and invisible) when the server has no site key.
 * Returns the box and what the form needs: wait = do not submit yet, token = proof to send, good for one request.
 */
export function useHumanCheck(action, busy) {
  const [siteKey, setSiteKey] = useState(null)
  const [token, setToken] = useState('')
  const [failed, setFailed] = useState(false)
  const [round, setRound] = useState(0)
  const box = useRef(null)
  const submitted = useRef(false)

  useEffect(() => {
    let alive = true
    humanCheckKey().then(key => alive && setSiteKey(key))
    return () => { alive = false }
  }, [])

  useEffect(() => {
    if (!siteKey) return
    let alive = true, widget
    setToken('')
    setFailed(false)
    loadTurnstile().then(turnstile => {
      if (!alive) return
      widget = turnstile.render(box.current, {
        sitekey: siteKey, action, language: 'vi', theme: 'light', size: 'flexible', 'response-field': false,
        callback: setToken,
        'expired-callback': () => setToken(''),
        'error-callback': () => { setToken(''); setFailed(true); return true },
      })
    }).catch(() => alive && setFailed(true))
    return () => { alive = false; if (widget) window.turnstile.remove(widget) }
  }, [siteKey, action, round])

  // The form is still here after a request, so it was refused and the token is spent: ask for a new one.
  useEffect(() => {
    if (busy) submitted.current = true
    else if (submitted.current) { submitted.current = false; setRound(value => value + 1) }
  }, [busy])

  return {
    token,
    wait: siteKey === null || (!!siteKey && !token),
    view: siteKey && <div className="human-check">
      <div ref={box}/>
      {failed && <p role="alert">Chưa tải được phần xác minh. Hãy kiểm tra mạng hoặc trình chặn quảng cáo.{' '}
        <button type="button" className="link" onClick={() => setRound(value => value + 1)}>Thử lại</button></p>}
    </div>,
  }
}
