export type HomeScreenStatus = 'unsupported' | 'unknown' | 'added' | 'missed'

export interface TelegramWebApp {
  initData: string
  version?: string
  isFullscreen?: boolean
  ready: () => void
  expand: () => void
  requestFullscreen?: () => void
  addToHomeScreen?: () => void
  checkHomeScreenStatus?: (callback: (status: HomeScreenStatus) => void) => void
  onEvent?: (
    event: 'homeScreenAdded' | 'activated',
    callback: () => void,
  ) => void
  offEvent?: (
    event: 'homeScreenAdded' | 'activated',
    callback: () => void,
  ) => void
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

  syncTelegramTheme(false)

  if (
    webApp?.requestFullscreen &&
    !webApp.isFullscreen &&
    supportsTelegramVersion(webApp.version, 8, 0)
  ) {
    webApp.requestFullscreen()
  }

  return webApp
}

export function syncTelegramTheme(isCover: boolean): void {
  const webApp = window.Telegram?.WebApp
  const color = isCover ? '#302447' : '#f7f8fa'

  if (webApp && supportsTelegramVersion(webApp.version, 6, 1)) {
    webApp.setHeaderColor?.(color)
    webApp.setBackgroundColor?.(color)
  }
  if (webApp && supportsTelegramVersion(webApp.version, 7, 10)) {
    webApp.setBottomBarColor?.(color)
  }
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
  return Boolean(
    webApp?.SettingsButton && supportsTelegramVersion(webApp.version, 7, 0),
  )
}

export function supportsTelegramHomeScreen(): boolean {
  const webApp = window.Telegram?.WebApp
  return Boolean(
    webApp?.initData &&
    webApp.addToHomeScreen &&
    webApp.checkHomeScreenStatus &&
    supportsTelegramVersion(webApp.version, 8, 0),
  )
}

export function supportsTelegramBackButton(): boolean {
  const webApp = window.Telegram?.WebApp
  return Boolean(
    webApp?.BackButton && supportsTelegramVersion(webApp.version, 6, 1),
  )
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
  return (
    major > requiredMajor || (major === requiredMajor && minor >= requiredMinor)
  )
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
