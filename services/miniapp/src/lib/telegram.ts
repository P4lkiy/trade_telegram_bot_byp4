export interface TelegramWebApp {
  initData: string
  version?: string
  isFullscreen?: boolean
  ready: () => void
  expand: () => void
  requestFullscreen?: () => void
  setHeaderColor?: (color: string) => void
  setBackgroundColor?: (color: string) => void
  setBottomBarColor?: (color: string) => void
  openLink: (url: string) => void
  openTelegramLink: (url: string) => void
  BackButton?: {
    show: () => void
    hide: () => void
    onClick: (callback: () => void) => void
    offClick: (callback: () => void) => void
  }
  SettingsButton?: {
    isVisible: boolean
    show: () => void
    hide: () => void
    onClick: (callback: () => void) => void
    offClick: (callback: () => void) => void
  }
  HapticFeedback?: {
    impactOccurred: (style: 'light' | 'medium' | 'heavy') => void
    notificationOccurred: (type: 'error' | 'success' | 'warning') => void
  }
}

declare global {
  interface Window {
    Telegram?: {
      WebApp: TelegramWebApp
    }
  }
}

export function initializeTelegramWebApp(): TelegramWebApp | null {
  const webApp = window.Telegram?.WebApp ?? null
  webApp?.ready()
  webApp?.expand()

  if (webApp && supportsTelegramVersion(webApp.version, 6, 1)) {
    webApp.setHeaderColor?.('#ffffff')
    webApp.setBackgroundColor?.('#f4f5f7')
  }

  if (webApp && supportsTelegramVersion(webApp.version, 7, 10)) {
    webApp.setBottomBarColor?.('#ffffff')
  }

  if (
    webApp?.requestFullscreen &&
    !webApp.isFullscreen &&
    supportsTelegramVersion(webApp.version, 8, 0)
  ) {
    webApp.requestFullscreen()
  }

  return webApp
}

export function getTelegramInitData(): string {
  return window.Telegram?.WebApp.initData ?? ''
}

export function notifySuccess(): void {
  notify('success')
}

export function notifyError(): void {
  notify('error')
}

function notify(type: 'error' | 'success'): void {
  const webApp = window.Telegram?.WebApp

  if (!webApp || !supportsHapticFeedback(webApp.version)) {
    return
  }

  webApp.HapticFeedback?.notificationOccurred(type)
}

function supportsHapticFeedback(version: string | undefined): boolean {
  return supportsTelegramVersion(version, 6, 1)
}

export function supportsTelegramSettingsButton(): boolean {
  const webApp = window.Telegram?.WebApp
  return Boolean(webApp?.SettingsButton && supportsTelegramVersion(webApp.version, 7, 0))
}

export function supportsTelegramBackButton(): boolean {
  const webApp = window.Telegram?.WebApp
  return Boolean(webApp?.BackButton && supportsTelegramVersion(webApp.version, 6, 1))
}

export function setupTelegramBackButton(onClick: () => void): () => void {
  const backButton = window.Telegram?.WebApp.BackButton
  if (!backButton || !supportsTelegramBackButton()) {
    return () => undefined
  }

  backButton.show()
  backButton.onClick(onClick)

  return () => {
    backButton.offClick(onClick)
    backButton.hide()
  }
}

export function setupTelegramSettingsButton(onClick: () => void): () => void {
  const settingsButton = window.Telegram?.WebApp.SettingsButton
  if (!settingsButton || !supportsTelegramSettingsButton()) {
    return () => undefined
  }

  settingsButton.show()
  settingsButton.onClick(onClick)

  return () => {
    settingsButton.offClick(onClick)
    settingsButton.hide()
  }
}

function supportsTelegramVersion(
  version: string | undefined,
  requiredMajor: number,
  requiredMinor: number,
): boolean {
  if (!version) {
    return false
  }

  const [major, minor = 0] = version.split('.').map(Number)
  return major > requiredMajor || (major === requiredMajor && minor >= requiredMinor)
}

export function openExternalLink(url: string): void {
  const webApp = window.Telegram?.WebApp
  if (url.startsWith('https://t.me/')) {
    webApp?.openTelegramLink(url)
    return
  }

  if (webApp) {
    webApp.openLink(url)
    return
  }

  window.open(url, '_blank', 'noopener,noreferrer')
}
