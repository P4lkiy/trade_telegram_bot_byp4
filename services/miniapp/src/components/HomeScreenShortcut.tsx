import { Check, Plus, Smartphone } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useI18n } from '../lib/i18n'
import {
  supportsTelegramHomeScreen,
  type HomeScreenStatus,
} from '../lib/telegram'

export function HomeScreenShortcut() {
  const { t } = useI18n()
  const [status, setStatus] = useState<HomeScreenStatus | null>(null)
  const [message, setMessage] = useState<'prompt' | 'failed' | null>(null)

  useEffect(() => {
    const webApp = window.Telegram?.WebApp
    if (!webApp || !supportsTelegramHomeScreen()) return

    let active = true
    let revision = 0
    const check = () => {
      const requestRevision = ++revision
      try {
        webApp.checkHomeScreenStatus?.((nextStatus) => {
          if (!active || requestRevision !== revision) return
          setStatus(nextStatus)
          setMessage(null)
        })
      } catch {
        if (active) setStatus(null)
      }
    }
    const added = () => {
      // Ignore an older status response arriving after the installation event.
      revision += 1
      if (active) {
        setStatus('added')
        setMessage(null)
      }
    }
    const visible = () => {
      if (document.visibilityState === 'visible') check()
    }

    webApp.onEvent?.('homeScreenAdded', added)
    webApp.onEvent?.('activated', check)
    document.addEventListener('visibilitychange', visible)
    check()

    return () => {
      active = false
      webApp.offEvent?.('homeScreenAdded', added)
      webApp.offEvent?.('activated', check)
      document.removeEventListener('visibilitychange', visible)
    }
  }, [])

  if (!status || status === 'unsupported') return null

  const installed = status === 'added'
  const addShortcut = () => {
    if (!supportsTelegramHomeScreen()) return
    setMessage('prompt')
    try {
      window.Telegram?.WebApp.addToHomeScreen?.()
    } catch {
      setMessage('failed')
    }
  }

  return (
    <>
      <button
        className="settings-row home-screen-row"
        type="button"
        disabled={installed}
        onClick={addShortcut}
      >
        <span className="settings-row-icon">
          <Smartphone size={21} />
        </span>
        <span className="settings-row-copy">
          <strong>
            {t(installed ? 'homeScreenAdded' : 'addToHomeScreen')}
          </strong>
          <small>
            {t(
              installed
                ? 'homeScreenAddedDescription'
                : 'homeScreenDescription',
            )}
          </small>
        </span>
        {installed ? <Check size={19} /> : <Plus size={19} />}
      </button>
      {message && (
        <p className="home-screen-message" role="status">
          {t(message === 'failed' ? 'homeScreenFailed' : 'homeScreenPrompt')}
        </p>
      )}
    </>
  )
}
