import { zodResolver } from '@hookform/resolvers/zod'
import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Banknote,
  Bell,
  BadgeCheck,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleX,
  ClipboardCheck,
  CreditCard,
  ExternalLink,
  Headphones,
  House,
  Languages,
  ArrowDownWideNarrow,
  LayoutGrid,
  LoaderCircle,
  LockKeyhole,
  MapPin,
  Maximize2,
  Minus,
  MessageSquareText,
  Package,
  Plus,
  ReceiptText,
  RefreshCw,
  Settings,
  Search,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  Truck,
  UserRound,
  X,
} from 'lucide-react'
import {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { ApiClient, ApiError, type StoreApi } from './lib/api'
import { DemoApi } from './lib/demo-api'
import { HomeScreenShortcut } from './components/HomeScreenShortcut'
import { ViewErrorBoundary } from './components/ViewErrorBoundary'
import { Modal } from './components/Modal'
import {
  createCheckoutAttempt,
  isCheckoutOutcomeUncertain,
  type CheckoutAttempt,
} from './lib/checkout-attempt'
import {
  filterCatalogProducts,
  getProductImage,
  getProductPrice,
  type CatalogAvailability,
  type CatalogSort,
} from './lib/catalog-utils'
import { useCatalog } from './lib/use-catalog'
import {
  fallbackTranslator,
  I18nProvider,
  languageOptions,
  useI18n,
  type AppLanguage,
} from './lib/i18n'
import {
  getTelegramInitData,
  initializeTelegramWebApp,
  notifyError,
  notifySuccess,
  openExternalLink,
  setupTelegramBackButton,
  setupTelegramSettingsButton,
  syncTelegramTheme,
  supportsTelegramBackButton,
  supportsTelegramSettingsButton,
} from './lib/telegram'
import type {
  AuthResponse,
  Cart,
  CartItem,
  CatalogProduct,
  CheckoutRequest,
  CheckoutResponse,
  CurrentUser,
  CustomerOrder,
  PreferredLanguage,
} from './lib/types'
import './App.css'
import { Brand } from './components/Brand'

const PhotoViewer = lazy(() => import('./components/PhotoViewer'))

type View = 'home' | 'catalog' | 'cart' | 'orders'
type SettingsView = 'menu' | 'account' | 'language' | 'notifications'
type BootState = 'initializing' | 'ready' | 'telegram-required' | 'failed'

function createAccessCodeSchema(message: string) {
  return z.object({
    accessCode: z.string().trim().min(8, message),
  })
}

function createCheckoutSchema(deliveryMessage: string) {
  return z.object({
    deliveryMethodId: z.string().min(1, deliveryMessage),
    recipientName: z.string().trim().max(256).optional(),
    recipientPhone: z.string().trim().max(64).optional(),
    address: z.string().trim().max(2000).optional(),
  })
}

type AccessCodeValues = { accessCode: string }
type CheckoutValues = {
  deliveryMethodId: string
  recipientName?: string
  recipientPhone?: string
  address?: string
}

type CatalogPreferences = {
  search: string
  availability: CatalogAvailability
  sort: CatalogSort
}

function App() {
  const isPreview =
    import.meta.env.DEV && import.meta.env.VITE_DEMO_MODE === 'true'
  const api = useMemo<StoreApi>(
    () => (isPreview ? new DemoApi() : new ApiClient()),
    [isPreview],
  )
  const [bootState, setBootState] = useState<BootState>('initializing')
  const [authError, setAuthError] = useState<string | null>(null)
  const [authAttempt, setAuthAttempt] = useState(0)
  const [session, setSession] = useState<AuthResponse | null>(null)
  const bootstrapTranslator = fallbackTranslator()

  useEffect(() => {
    let isCurrent = true

    async function authenticate(): Promise<void> {
      setBootState('initializing')
      setAuthError(null)
      initializeTelegramWebApp()
      const initData = isPreview ? 'local-preview' : getTelegramInitData()

      if (!initData) {
        if (isCurrent) {
          setBootState('telegram-required')
        }
        return
      }

      try {
        const auth = await api.authenticateTelegram(initData)
        api.setSessionToken(auth.session_token)
        if (api instanceof ApiClient) {
          api.setSessionRecovery(async () => {
            const fresh = await api.authenticateTelegram(getTelegramInitData())
            if (fresh.telegram_user_id !== auth.telegram_user_id)
              throw new ApiError(401, 'Сессия изменилась')
            return fresh.session_token
          })
        }
        if (isCurrent) {
          setSession(auth)
          setBootState('ready')
        }
      } catch (error) {
        if (isCurrent) {
          setAuthError(toUserMessage(error))
          setBootState('failed')
        }
      }
    }

    void authenticate()
    return () => {
      isCurrent = false
    }
  }, [api, authAttempt, isPreview])

  const userQuery = useQuery({
    queryKey: ['current-user'],
    queryFn: () => api.getCurrentUser(),
    enabled: bootState === 'ready' && session !== null,
  })

  if (bootState === 'initializing') {
    return <LoadingScreen label={bootstrapTranslator.t('connectingStore')} />
  }

  if (bootState === 'telegram-required') {
    return (
      <StatusScreen
        icon={<LockKeyhole size={28} />}
        title={bootstrapTranslator.t('telegramRequiredTitle')}
        description={bootstrapTranslator.t('telegramRequiredDescription')}
      />
    )
  }

  if (bootState === 'failed') {
    return (
      <StatusScreen
        icon={<AlertTriangle size={28} />}
        title={bootstrapTranslator.t('loginFailed')}
        description={authError ?? bootstrapTranslator.t('serviceUnavailable')}
        actionLabel={bootstrapTranslator.t('retry')}
        onAction={() => setAuthAttempt((value) => value + 1)}
      />
    )
  }

  if (userQuery.isPending) {
    return <LoadingScreen label={bootstrapTranslator.t('checkingAccess')} />
  }

  if (userQuery.isError) {
    return (
      <StatusScreen
        icon={<AlertTriangle size={28} />}
        title={bootstrapTranslator.t('profileFailed')}
        description={toUserMessage(
          userQuery.error,
          bootstrapTranslator.language,
        )}
        actionLabel={bootstrapTranslator.t('retry')}
        onAction={() => void userQuery.refetch()}
      />
    )
  }

  return (
    <I18nProvider language={userQuery.data.preferred_language}>
      <MiniApp
        api={api}
        user={userQuery.data}
        firstName={session?.first_name ?? null}
        onUserUpdated={() => void userQuery.refetch()}
      />
    </I18nProvider>
  )
}

function MiniApp({
  api,
  user,
  firstName,
  onUserUpdated,
}: {
  api: StoreApi
  user: CurrentUser
  firstName: string | null
  onUserUpdated: () => void
}) {
  const { t } = useI18n()

  if (user.access_status === 'blocked') {
    return (
      <StatusScreen
        icon={<CircleX size={28} />}
        title={t('blockedTitle')}
        description={t('blockedDescription')}
      />
    )
  }

  if (user.access_status === 'no_access') {
    return <AccessCodeScreen api={api} onUserUpdated={onUserUpdated} />
  }

  if (user.age_verification_required && user.age_status === 'pending') {
    return (
      <StatusScreen
        icon={<ShieldCheck size={28} />}
        title={t('agePendingTitle')}
        description={t('agePendingDescription')}
      />
    )
  }

  if (user.age_verification_required && user.age_status === 'rejected') {
    return (
      <StatusScreen
        icon={<CircleX size={28} />}
        title={t('ageRejectedTitle')}
        description={t('ageRejectedDescription')}
      />
    )
  }

  return <Storefront api={api} user={user} firstName={firstName} />
}

function AccessCodeScreen({
  api,
  onUserUpdated,
}: {
  api: StoreApi
  onUserUpdated: () => void
}) {
  const { t, language } = useI18n()
  const accessCodeSchema = useMemo(
    () => createAccessCodeSchema(t('invalidAccessCode')),
    [t],
  )
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<AccessCodeValues>({
    resolver: zodResolver(accessCodeSchema),
    defaultValues: { accessCode: '' },
  })
  const redeemMutation = useMutation({
    mutationFn: (accessCode: string) => api.redeemAccessCode(accessCode),
    onSuccess: () => {
      notifySuccess()
      onUserUpdated()
    },
    onError: (error) => {
      notifyError()
      setError('accessCode', { message: toUserMessage(error, language) })
    },
  })

  const onSubmit = ({ accessCode }: AccessCodeValues) => {
    redeemMutation.mutate(accessCode.toUpperCase())
  }

  return (
    <>
      <main className="access-page">
        <Brand className="entry-brand" />
        <div className="access-mark" aria-hidden="true">
          <LockKeyhole size={28} />
        </div>
        <p className="eyebrow">VEYRO</p>
        <h1>{t('accessCode')}</h1>
        <p className="supporting-copy">{t('accessCodeDescription')}</p>
        <form className="access-form" onSubmit={handleSubmit(onSubmit)}>
          <label className="field">
            <span>{t('code')}</span>
            <input
              autoCapitalize="characters"
              autoComplete="one-time-code"
              placeholder={t('codePlaceholder')}
              {...register('accessCode')}
            />
            {errors.accessCode && (
              <small className="field-error">{errors.accessCode.message}</small>
            )}
          </label>
          <button
            className="button button-primary"
            type="submit"
            disabled={redeemMutation.isPending}
          >
            {redeemMutation.isPending ? (
              <LoaderCircle className="spin" size={18} />
            ) : (
              <Check size={18} />
            )}
            {t('activate')}
          </button>
        </form>
      </main>
      {redeemMutation.isPending && (
        <LoadingOverlay label={t('activatingAccess')} />
      )}
    </>
  )
}

function Storefront({
  api,
  user,
  firstName,
}: {
  api: StoreApi
  user: CurrentUser
  firstName: string | null
}) {
  const queryClient = useQueryClient()
  const { language, t } = useI18n()
  const [view, setView] = useState<View>('home')
  const [selectedProduct, setSelectedProduct] = useState<CatalogProduct | null>(
    null,
  )
  const [isCheckoutOpen, setCheckoutOpen] = useState(false)
  const [isSettingsOpen, setSettingsOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [catalogPreferences, setCatalogPreferences] =
    useState<CatalogPreferences>({
      search: '',
      availability: 'all',
      sort: 'default',
    })
  const [checkoutDraft, setCheckoutDraft] = useState<CheckoutValues>({
    deliveryMethodId: '',
  })
  const [checkoutAttempt, setCheckoutAttempt] =
    useState<CheckoutAttempt | null>(null)
  const scrollPositions = useRef<Record<View, number>>({
    home: 0,
    catalog: 0,
    cart: 0,
    orders: 0,
  })
  const openSettings = useCallback(() => setSettingsOpen(true), [])
  const hasNativeSettingsButton = supportsTelegramSettingsButton()
  const cartQuery = useQuery({
    queryKey: ['cart'],
    queryFn: () => api.getCart(),
  })
  const cart = cartQuery.data ?? { cart_id: null, items: [] }
  const updateCartMutation = useMutation({
    onMutate: () => queryClient.cancelQueries({ queryKey: ['cart'] }),
    mutationFn: ({
      variantId,
      quantity,
    }: {
      variantId: string
      quantity: number
    }) => api.setCartItemQuantity(variantId, quantity),
    onSuccess: (nextCart) => {
      queryClient.setQueryData(['cart'], nextCart)
      notifySuccess()
    },
    onError: (error) => {
      notifyError()
      if (error instanceof ApiError && error.status === 409) {
        void queryClient.invalidateQueries({ queryKey: ['cart'] })
        void queryClient.invalidateQueries({ queryKey: ['catalog-products'] })
      }
    },
  })
  const clearCartMutation = useMutation({
    onMutate: () => queryClient.cancelQueries({ queryKey: ['cart'] }),
    mutationFn: () => api.clearCart(),
    onSuccess: () => {
      queryClient.setQueryData<Cart>(['cart'], { cart_id: null, items: [] })
      notifySuccess()
    },
    onError: () => notifyError(),
  })
  const cartQuantity = cart.items.reduce((sum, item) => sum + item.quantity, 0)

  const changeView = (nextView: View) => {
    scrollPositions.current[view] = window.scrollY
    setView(nextView)
    requestAnimationFrame(() =>
      window.scrollTo({
        top: scrollPositions.current[nextView],
        behavior: 'instant',
      }),
    )
  }

  useEffect(() => {
    syncTelegramTheme(
      view === 'home' && !selectedProduct && !isCheckoutOpen && !isSettingsOpen,
    )
  }, [view, selectedProduct, isCheckoutOpen, isSettingsOpen])

  useEffect(() => {
    if (!hasNativeSettingsButton) {
      return undefined
    }

    return setupTelegramSettingsButton(openSettings)
  }, [hasNativeSettingsButton, openSettings])

  const setItemQuantity = (variantId: string, quantity: number) => {
    if (
      checkoutAttempt ||
      clearCartMutation.isPending ||
      updateCartMutation.isPending
    )
      return
    updateCartMutation.mutate({ variantId, quantity })
  }

  const handleCheckoutCreated = (order: CheckoutResponse) => {
    void queryClient.invalidateQueries({ queryKey: ['cart'] })
    void queryClient.invalidateQueries({ queryKey: ['orders'] })
    setCheckoutOpen(false)
    setCheckoutDraft({ deliveryMethodId: '' })
    setCheckoutAttempt(null)
    changeView('orders')
    setNotice(t('order', { id: shortId(order.id) }) + ' ' + t('pendingReview'))
    notifySuccess()
  }

  const storeHeader = (
    <header className="topbar">
      <div className="brand-block">
        <Brand light={view === 'home'} />
        {view !== 'home' && (
          <p className="greeting">
            {firstName ? t('greeting', { name: firstName }) : t('personalShop')}
          </p>
        )}
      </div>
      {!hasNativeSettingsButton && (
        <div className="topbar-actions">
          <button
            className="icon-button"
            type="button"
            title={t('settings')}
            aria-label={t('settings')}
            onClick={openSettings}
          >
            <Settings size={20} />
          </button>
        </div>
      )}
    </header>
  )

  const storeNotice = notice && (
    <div className="notice" role="status">
      <BadgeCheck size={18} />
      <span>{notice}</span>
      <button
        type="button"
        className="notice-dismiss"
        title={t('closeNotice')}
        aria-label={t('closeNotice')}
        onClick={() => setNotice(null)}
      >
        <X size={16} />
      </button>
    </div>
  )

  const checkoutRecovery = checkoutAttempt && !isCheckoutOpen && (
    <div className="notice checkout-recovery" role="status">
      <AlertTriangle size={18} />
      <span>{t('checkoutUncertain')}</span>
      <button className="text-button" onClick={() => setCheckoutOpen(true)}>
        {t('resumeCheckout')}
      </button>
    </div>
  )

  return (
    <div className={'app-shell' + (view === 'home' ? ' home-shell' : '')}>
      {view === 'home' ? (
        <CollectionBanner onOpenCatalog={() => changeView('catalog')}>
          {storeHeader}
          {storeNotice}
          {checkoutRecovery}
        </CollectionBanner>
      ) : (
        storeHeader
      )}

      {view !== 'home' && storeNotice}
      {view !== 'home' && checkoutRecovery}

      {view !== 'home' && (
        <main className="content">
          {view === 'catalog' && (
            <CatalogView
              api={api}
              cart={cart}
              onSelectProduct={setSelectedProduct}
              preferences={catalogPreferences}
              onPreferencesChange={setCatalogPreferences}
            />
          )}
          {view === 'cart' && (
            <CartView
              cart={cart}
              isLoading={cartQuery.isPending}
              isUpdating={
                updateCartMutation.isPending || checkoutAttempt !== null
              }
              isClearing={clearCartMutation.isPending}
              updatingVariantId={
                updateCartMutation.isPending
                  ? updateCartMutation.variables?.variantId
                  : undefined
              }
              mutationError={
                updateCartMutation.isError
                  ? toUserMessage(updateCartMutation.error, language)
                  : clearCartMutation.isError
                    ? toUserMessage(clearCartMutation.error, language)
                    : null
              }
              errorVariantId={
                updateCartMutation.isError
                  ? updateCartMutation.variables?.variantId
                  : undefined
              }
              onRetryMutation={() => {
                if (
                  checkoutAttempt ||
                  updateCartMutation.isPending ||
                  clearCartMutation.isPending
                )
                  return
                if (updateCartMutation.isError && updateCartMutation.variables)
                  updateCartMutation.mutate(updateCartMutation.variables)
                else clearCartMutation.mutate()
              }}
              onRetryCart={() => void cartQuery.refetch()}
              onBrowse={() => changeView('catalog')}
              error={
                cartQuery.isError
                  ? toUserMessage(cartQuery.error, language)
                  : null
              }
              onSetQuantity={setItemQuantity}
              onClear={() => {
                if (
                  !checkoutAttempt &&
                  !updateCartMutation.isPending &&
                  !clearCartMutation.isPending
                )
                  clearCartMutation.mutate()
              }}
              onCheckout={() => setCheckoutOpen(true)}
            />
          )}
          {view === 'orders' && <OrdersView api={api} />}
        </main>
      )}

      <nav
        className="tabbar"
        aria-label={
          t('home') +
          ', ' +
          t('catalog') +
          ', ' +
          t('cart') +
          ', ' +
          t('orders')
        }
      >
        <TabButton
          icon={<House size={22} />}
          label={t('home')}
          active={view === 'home'}
          onClick={() => changeView('home')}
        />
        <TabButton
          icon={<LayoutGrid size={22} />}
          label={t('catalog')}
          active={view === 'catalog'}
          onClick={() => changeView('catalog')}
        />
        <TabButton
          icon={<ShoppingBag size={22} />}
          label={t('cart')}
          active={view === 'cart'}
          onClick={() => changeView('cart')}
          badge={cartQuantity}
        />
        <TabButton
          icon={<ReceiptText size={22} />}
          label={t('orders')}
          active={view === 'orders'}
          onClick={() => changeView('orders')}
        />
      </nav>

      {selectedProduct && (
        <ProductSheet
          key={selectedProduct.id}
          product={selectedProduct}
          cart={cart}
          isUpdating={
            updateCartMutation.isPending || clearCartMutation.isPending
          }
          isLocked={checkoutAttempt !== null}
          error={
            updateCartMutation.isError &&
            selectedProduct.variants.some(
              (variant) =>
                variant.id === updateCartMutation.variables?.variantId,
            )
              ? toUserMessage(updateCartMutation.error, language)
              : null
          }
          onRetry={() => {
            if (
              !checkoutAttempt &&
              !updateCartMutation.isPending &&
              !clearCartMutation.isPending &&
              updateCartMutation.variables
            )
              updateCartMutation.mutate(updateCartMutation.variables)
          }}
          onClose={() => setSelectedProduct(null)}
          onSetQuantity={setItemQuantity}
        />
      )}
      {isCheckoutOpen && (
        <CheckoutSheet
          api={api}
          cart={cart}
          draft={checkoutDraft}
          onSaveDraft={setCheckoutDraft}
          attempt={checkoutAttempt}
          onAttemptChange={setCheckoutAttempt}
          onClose={() => setCheckoutOpen(false)}
          onCreated={handleCheckoutCreated}
        />
      )}
      {isSettingsOpen && (
        <SettingsSheet
          api={api}
          user={user}
          onClose={() => setSettingsOpen(false)}
          onUpdated={(user) => {
            queryClient.setQueryData(['current-user'], user)
          }}
        />
      )}
    </div>
  )
}

function CollectionBanner({
  children,
  onOpenCatalog,
}: {
  children: ReactNode
  onOpenCatalog: () => void
}) {
  const { t } = useI18n()

  return (
    <main className="collection-banner" aria-label={t('home')}>
      {children}
      <div className="collection-body">
        <div className="collection-copy">
          <p className="collection-eyebrow">VEYRO</p>
          <h1>{t('collection')}</h1>
          <p className="collection-description">{t('collectionDescription')}</p>
          <button
            className="button collection-button"
            type="button"
            onClick={onOpenCatalog}
          >
            <span>{t('browseCatalog')}</span>
            <span className="collection-button-icon">
              <ArrowRight size={20} />
            </span>
          </button>
        </div>
      </div>
    </main>
  )
}

function SettingsSheet({
  api,
  user,
  onClose,
  onUpdated,
}: {
  api: StoreApi
  user: CurrentUser
  onClose: () => void
  onUpdated: (user: CurrentUser) => void
}) {
  const { t } = useI18n()
  const [view, setView] = useState<SettingsView>('menu')
  const [statusMessage, setStatusMessage] = useState<string | null>(null)
  const language = user.preferred_language
  const languageLabel =
    languageOptions.find((option) => option.code === language)?.label ??
    language.toUpperCase()
  const supportUrl = import.meta.env.VITE_SUPPORT_URL?.trim() || null
  const feedbackUrl = import.meta.env.VITE_FEEDBACK_URL?.trim() || null
  const hasNativeBackButton = supportsTelegramBackButton()
  const updateLanguageMutation = useMutation({
    mutationFn: (nextLanguage: PreferredLanguage) =>
      api.updatePreferredLanguage(nextLanguage),
    onSuccess: (updatedUser) => {
      onUpdated(updatedUser)
      setView('account')
      setStatusMessage(
        fallbackTranslator(updatedUser.preferred_language).t('languageSaved'),
      )
      notifySuccess()
    },
    onError: notifyError,
  })
  const updateNotificationsMutation = useMutation({
    mutationFn: (enabled: boolean) => api.updateOrderNotifications(enabled),
    onSuccess: (updatedUser) => {
      onUpdated(updatedUser)
      setStatusMessage(
        fallbackTranslator(updatedUser.preferred_language).t(
          'notificationsSaved',
        ),
      )
      notifySuccess()
    },
    onError: notifyError,
  })
  const title =
    view === 'account'
      ? t('account')
      : view === 'language'
        ? t('language')
        : view === 'notifications'
          ? t('notifications')
          : t('settings')

  const goBack = useCallback(() => {
    setStatusMessage(null)
    setView(view === 'language' ? 'account' : 'menu')
  }, [view])

  useEffect(() => {
    if (!hasNativeBackButton) {
      return undefined
    }

    return setupTelegramBackButton(view === 'menu' ? onClose : goBack)
  }, [goBack, hasNativeBackButton, onClose, view])

  const openConfiguredLink = (
    url: string | null,
    unavailableMessage: string,
  ) => {
    setStatusMessage(null)
    if (!url) {
      setStatusMessage(unavailableMessage)
      notifyError()
      return
    }

    openExternalLink(url)
  }

  return (
    <>
      <Modal className="settings-sheet" title={t('settings')} onClose={onClose}>
        <div className="sheet-header settings-header">
          {hasNativeBackButton || view === 'menu' ? (
            <span className="settings-header-spacer" aria-hidden="true" />
          ) : (
            <button
              className="icon-button"
              type="button"
              title={t('back')}
              aria-label={t('back')}
              onClick={goBack}
            >
              <ChevronLeft size={22} />
            </button>
          )}
          <Brand />
          {hasNativeBackButton ? (
            <span className="settings-header-spacer" aria-hidden="true" />
          ) : (
            <button
              className="icon-button"
              type="button"
              title={t('close')}
              aria-label={t('close')}
              onClick={onClose}
            >
              <X size={20} />
            </button>
          )}
        </div>
        <div className="sheet-content settings-content">
          <h1 className="settings-page-title">{title}</h1>
          {view === 'menu' && (
            <>
              <SettingsGroup title={t('accountSection')}>
                <SettingsMenuRow
                  icon={<UserRound size={21} />}
                  title={t('account')}
                  description={t('accountDescription')}
                  onClick={() => setView('account')}
                />
                <SettingsMenuRow
                  icon={<Bell size={21} />}
                  title={t('notifications')}
                  description={t('notificationsDescription')}
                  onClick={() => setView('notifications')}
                />
                <HomeScreenShortcut />
              </SettingsGroup>
              <SettingsGroup title={t('helpSection')}>
                <SettingsMenuRow
                  icon={<Headphones size={21} />}
                  title={t('support')}
                  description={t('supportDescription')}
                  external
                  onClick={() =>
                    openConfiguredLink(supportUrl, t('supportUnavailable'))
                  }
                />
                <SettingsMenuRow
                  icon={<MessageSquareText size={21} />}
                  title={t('feedback')}
                  description={t('feedbackDescription')}
                  external
                  onClick={() =>
                    openConfiguredLink(feedbackUrl, t('feedbackUnavailable'))
                  }
                />
              </SettingsGroup>
            </>
          )}

          {view === 'account' && (
            <SettingsGroup title={t('account')}>
              <SettingsMenuRow
                icon={<Languages size={21} />}
                title={t('language')}
                description={t('interfaceLanguageDescription')}
                value={languageLabel}
                onClick={() => setView('language')}
              />
            </SettingsGroup>
          )}

          {view === 'language' && (
            <div className="settings-page">
              <p className="settings-page-description">
                {t('interfaceLanguageDescription')}
              </p>
              <div className="settings-list language-list">
                {languageOptions.map((option) => (
                  <button
                    className={
                      'settings-language-row' +
                      (option.code === language ? ' selected' : '')
                    }
                    type="button"
                    key={option.code}
                    disabled={
                      updateLanguageMutation.isPending ||
                      option.code === language
                    }
                    onClick={() => updateLanguageMutation.mutate(option.code)}
                  >
                    <span>{option.label}</span>
                    {option.code === language && <Check size={19} />}
                  </button>
                ))}
              </div>
              {updateLanguageMutation.isError && (
                <p className="form-error">
                  {toUserMessage(updateLanguageMutation.error, language)}
                </p>
              )}
            </div>
          )}

          {view === 'notifications' && (
            <SettingsGroup title={t('notifications')}>
              <label className="settings-toggle-row">
                <span className="settings-row-icon">
                  <Bell size={21} />
                </span>
                <span className="settings-row-copy">
                  <strong>{t('orderNotifications')}</strong>
                  <small>{t('orderNotificationsDescription')}</small>
                </span>
                {updateNotificationsMutation.isPending ? (
                  <LoaderCircle className="spin" size={21} />
                ) : (
                  <>
                    <input
                      type="checkbox"
                      checked={user.order_notifications_enabled}
                      onChange={(event) =>
                        updateNotificationsMutation.mutate(event.target.checked)
                      }
                    />
                    <span className="toggle-control" aria-hidden="true">
                      <span />
                    </span>
                  </>
                )}
              </label>
              {updateNotificationsMutation.isError && (
                <p className="form-error settings-form-error">
                  {toUserMessage(updateNotificationsMutation.error, language)}
                </p>
              )}
            </SettingsGroup>
          )}

          {statusMessage && <p className="settings-status">{statusMessage}</p>}
        </div>
      </Modal>
      {updateLanguageMutation.isPending && (
        <LoadingOverlay label={t('savingLanguage')} />
      )}
    </>
  )
}

function SettingsGroup({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) {
  return (
    <section className="settings-group">
      <p className="settings-group-title">{title}</p>
      <div className="settings-list">{children}</div>
    </section>
  )
}

function SettingsMenuRow({
  icon,
  title,
  description,
  value,
  external = false,
  onClick,
}: {
  icon: ReactNode
  title: string
  description: string
  value?: string
  external?: boolean
  onClick: () => void
}) {
  return (
    <button className="settings-row" type="button" onClick={onClick}>
      <span className="settings-row-icon">{icon}</span>
      <span className="settings-row-copy">
        <strong>{title}</strong>
        <small>{description}</small>
      </span>
      {value && <span className="settings-row-value">{value}</span>}
      {external ? <ExternalLink size={18} /> : <ChevronRight size={19} />}
    </button>
  )
}

function CatalogView({
  api,
  cart,
  onSelectProduct,
  preferences,
  onPreferencesChange,
}: {
  api: StoreApi
  cart: Cart
  onSelectProduct: (product: CatalogProduct) => void
  preferences: CatalogPreferences
  onPreferencesChange: (preferences: CatalogPreferences) => void
}) {
  const { language, t } = useI18n()
  const catalogQuery = useCatalog(api)
  const { search, availability, sort } = preferences
  const setSearch = (search: string) =>
    onPreferencesChange({ ...preferences, search })
  const setAvailability = (availability: CatalogAvailability) =>
    onPreferencesChange({ ...preferences, availability })
  const setSort = (sort: CatalogSort) =>
    onPreferencesChange({ ...preferences, sort })
  const products = useMemo(
    () => catalogQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [catalogQuery.data],
  )
  const filtered = useMemo(
    () => filterCatalogProducts(products, search, availability, sort, language),
    [products, search, availability, sort, language],
  )
  const filtering = Boolean(
    search.trim() || availability !== 'all' || sort !== 'default',
  )
  const {
    fetchNextPage,
    hasNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
  } = catalogQuery

  useEffect(() => {
    if (
      filtering &&
      hasNextPage &&
      !isFetchingNextPage &&
      !isFetchNextPageError
    ) {
      void fetchNextPage()
    }
  }, [
    filtering,
    hasNextPage,
    isFetchingNextPage,
    isFetchNextPageError,
    fetchNextPage,
  ])

  const clearFilters = () => {
    onPreferencesChange({ search: '', availability: 'all', sort: 'default' })
  }

  const cartQuantities = new Map(
    cart.items.map((item) => [item.product_variant_id, item.quantity]),
  )

  return (
    <section className="catalog-view">
      <div className="section-heading catalog-heading" id="catalog-products">
        <div>
          <h2>{t('allProducts')}</h2>
        </div>
        {catalogQuery.data && (
          <span
            className="catalog-count"
            aria-label={t('loadedProducts', { count: filtered.length })}
          >
            {filtered.length}
            {hasNextPage ? '+' : ''}
          </span>
        )}
      </div>
      <div className="catalog-tools">
        <div className="catalog-search">
          <Search size={19} aria-hidden="true" />
          <input
            type="search"
            value={search}
            placeholder={t('searchProducts')}
            aria-label={t('searchProducts')}
            onChange={(event) => setSearch(event.target.value)}
          />
          {search && (
            <button
              className="catalog-search-clear"
              type="button"
              title={t('clearSearch')}
              aria-label={t('clearSearch')}
              onClick={() => setSearch('')}
            >
              <X size={18} />
            </button>
          )}
        </div>
        <div className="catalog-filter-row">
          <div
            className="catalog-stock-filter"
            role="group"
            aria-label={t('availabilityFilter')}
          >
            {(['all', 'available', 'unavailable'] as const).map((value) => (
              <button
                type="button"
                key={value}
                aria-pressed={availability === value}
                onClick={() => setAvailability(value)}
              >
                {t(
                  value === 'all'
                    ? 'allFilter'
                    : value === 'available'
                      ? 'inStock'
                      : 'outOfStock',
                )}
              </button>
            ))}
          </div>
          <label className="catalog-sort">
            <ArrowDownWideNarrow size={18} aria-hidden="true" />
            <select
              aria-label={t('sortProducts')}
              value={sort}
              onChange={(event) => setSort(event.target.value as CatalogSort)}
            >
              <option value="default">{t('sortDefault')}</option>
              <option value="price-asc">{t('sortPriceAsc')}</option>
              <option value="price-desc">{t('sortPriceDesc')}</option>
              <option value="name">{t('sortName')}</option>
            </select>
          </label>
        </div>
      </div>
      {catalogQuery.isPending && (
        <Skeletons kind="catalog" label={t('loadingCatalog')} />
      )}
      {(catalogQuery.isError || isFetchNextPageError) && (
        <InlineError
          message={toUserMessage(catalogQuery.error, language)}
          onRetry={() =>
            void (isFetchNextPageError
              ? fetchNextPage()
              : catalogQuery.refetch())
          }
        />
      )}
      {catalogQuery.data && products.length === 0 && (
        <EmptyState
          icon={<Package size={26} />}
          title={t('catalogEmpty')}
          description={t('catalogEmptyDescription')}
        />
      )}
      {products.length > 0 &&
        filtered.length === 0 &&
        !hasNextPage &&
        !catalogQuery.isError && (
          <div className="catalog-no-results">
            <EmptyState
              icon={<Search size={26} />}
              title={t('noSearchResults')}
              description={t('noSearchResultsDescription')}
            />
            <button
              className="button button-secondary"
              type="button"
              onClick={clearFilters}
            >
              <RefreshCw size={16} />
              {t('resetFilters')}
            </button>
          </div>
        )}
      {filtering && isFetchingNextPage && (
        <p className="catalog-loading" role="status">
          <LoaderCircle size={16} className="spin" />
          {t('loadingCatalog')}
        </p>
      )}
      <div className="product-grid">
        {filtered.map((product) => (
          <ProductCard
            key={product.id}
            product={product}
            cartQuantities={cartQuantities}
            onClick={() => onSelectProduct(product)}
          />
        ))}
      </div>
      {hasNextPage && !isFetchNextPageError && !filtering && (
        <button
          className="button button-secondary catalog-load-more"
          type="button"
          disabled={isFetchingNextPage}
          onClick={() => void fetchNextPage()}
        >
          {isFetchingNextPage ? (
            <LoaderCircle size={18} className="spin" />
          ) : (
            <Plus size={18} />
          )}
          {t('loadMoreProducts')}
        </button>
      )}
    </section>
  )
}

function ProductCard({
  product,
  cartQuantities,
  onClick,
}: {
  product: CatalogProduct
  cartQuantities: Map<string, number>
  onClick: () => void
}) {
  const { formatMoney, t, variants } = useI18n()
  const price = getProductPrice(product)
  const inCart = product.variants.reduce(
    (quantity, variant) => quantity + (cartQuantities.get(variant.id) ?? 0),
    0,
  )
  const image = getProductImage(product)

  return (
    <button
      className="product-card"
      type="button"
      title={product.title}
      onClick={onClick}
      disabled={!product.variants.length}
    >
      <ProductImage src={image} alt={product.title} loading="lazy" />
      <div className="product-card-body">
        <div className="product-card-topline">
          <span
            className={
              product.is_available ? 'availability available' : 'availability'
            }
          >
            {product.is_available ? t('inStock') : t('outOfStock')}
          </span>
          {inCart > 0 && (
            <span className="in-cart">{t('inCart', { quantity: inCart })}</span>
          )}
        </div>
        <h2>{product.title}</h2>
        <p className="product-meta">
          {product.variants.length > 0
            ? String(product.variants.length) +
              ' ' +
              variants(product.variants.length)
            : t('unavailable')}
        </p>
        <p className="product-variant-preview">
          {product.variants
            .slice(0, 2)
            .map((variant) => variant.title)
            .join(' · ')}
          {product.variants.length > 2
            ? ` +${product.variants.length - 2}`
            : ''}
        </p>
        <div className="product-card-bottom">
          <strong>
            {price
              ? price.isRange
                ? t('fromPrice', {
                    price: formatMoney(price.amount, price.currency),
                  })
                : formatMoney(price.amount, price.currency)
              : t('unavailable')}
          </strong>
        </div>
      </div>
    </button>
  )
}

function ProductSheet({
  product,
  cart,
  isUpdating,
  onClose,
  onSetQuantity,
  error,
  onRetry,
  isLocked,
}: {
  product: CatalogProduct
  cart: Cart
  isUpdating: boolean
  onClose: () => void
  onSetQuantity: (variantId: string, quantity: number) => void
  error: string | null
  onRetry: () => void
  isLocked: boolean
}) {
  const { formatMoney, t } = useI18n()
  const initialVariant =
    product.variants.find((variant) => variant.is_available) ??
    product.variants[0]
  const [selectedVariantId, setSelectedVariantId] = useState(
    initialVariant?.id ?? '',
  )
  const selectedVariant =
    product.variants.find((variant) => variant.id === selectedVariantId) ??
    initialVariant
  const cartQuantity =
    cart.items.find((item) => item.product_variant_id === selectedVariant?.id)
      ?.quantity ?? 0
  const variantImageUrls =
    selectedVariant?.images.map((image) => image.image_url) ?? []
  const imageUrls =
    variantImageUrls.length > 0
      ? variantImageUrls
      : product.images.map((image) => image.image_url)
  const nextQuantity = cartQuantity > 0 ? cartQuantity + 1 : 1

  if (!selectedVariant) {
    return null
  }

  return (
    <Modal className="product-sheet" title={product.title} onClose={onClose}>
      <div className="sheet-header">
        <span className="sheet-header-spacer" aria-hidden="true" />
        <Brand />
        <button
          className="icon-button"
          type="button"
          title={t('close')}
          aria-label={t('close')}
          onClick={onClose}
        >
          <X size={20} />
        </button>
      </div>
      <ProductGallery
        key={selectedVariant.id}
        images={imageUrls}
        title={product.title + ' / ' + selectedVariant.title}
      />
      <div className="sheet-content">
        <span
          className={
            selectedVariant.is_available
              ? 'availability available'
              : 'availability'
          }
        >
          {selectedVariant.is_available ? t('inStock') : t('outOfStock')}
        </span>
        <h1>{product.title}</h1>
        {product.description && (
          <p className="product-description">{product.description}</p>
        )}
        <fieldset className="variant-fieldset">
          <legend>{t('variant')}</legend>
          <div className="variant-list">
            {product.variants.map((variant) => (
              <button
                className={
                  'variant-option' +
                  (variant.id === selectedVariant.id ? ' selected' : '')
                }
                type="button"
                key={variant.id}
                onClick={() => {
                  setSelectedVariantId(variant.id)
                }}
                aria-pressed={variant.id === selectedVariant.id}
              >
                <span>
                  <strong>{variant.title}</strong>
                  <small>
                    {variant.is_available
                      ? t('remaining', {
                          quantity: variant.available_quantity,
                        })
                      : t('outOfStock')}
                  </small>
                </span>
                <span className="variant-option-price">
                  <span className="variant-selection-mark" aria-hidden="true">
                    <Check size={14} />
                  </span>
                  <span className="variant-price-amount">
                    {formatMoney(variant.price_amount, variant.currency)}
                  </span>
                </span>
              </button>
            ))}
          </div>
        </fieldset>
        {error && <InlineError message={error} onRetry={onRetry} />}
        {isLocked && (
          <p className="recovery-message">{t('checkoutUncertain')}</p>
        )}
        <div className="product-action">
          <div>
            <span>{t('price')}</span>
            <strong>
              {formatMoney(
                selectedVariant.price_amount,
                selectedVariant.currency,
              )}
            </strong>
          </div>
          <button
            className="button button-primary"
            type="button"
            disabled={!selectedVariant.is_available || isUpdating || isLocked}
            onClick={() => onSetQuantity(selectedVariant.id, nextQuantity)}
          >
            {isUpdating ? (
              <LoaderCircle className="spin" size={18} />
            ) : (
              <Plus size={18} />
            )}
            {cartQuantity > 0 ? t('addAnother') : t('addToCart')}
          </button>
        </div>
      </div>
    </Modal>
  )
}

function ProductGallery({
  images,
  title,
}: {
  images: string[]
  title: string
}) {
  const { t } = useI18n()
  const track = useRef<HTMLDivElement>(null)
  const thumbnails = useRef<HTMLDivElement>(null)
  const [selectedIndex, setSelectedIndex] = useState(0)
  const [viewerIndex, setViewerIndex] = useState(0)
  const [viewerOpen, setViewerOpen] = useState(false)
  const closeViewer = useCallback(() => setViewerOpen(false), [])
  const slides = images.length ? images : [undefined]

  const selectImage = useCallback(
    (index: number) => {
      const target = track.current
      if (!target) return
      target.scrollTo({
        left:
          Math.max(0, Math.min(index, slides.length - 1)) * target.clientWidth,
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches
          ? 'instant'
          : 'smooth',
      })
    },
    [slides.length],
  )

  const openViewer = (index: number) => {
    setViewerIndex(index)
    setViewerOpen(true)
  }

  useEffect(() => {
    const strip = thumbnails.current
    const selected = strip?.children[selectedIndex] as HTMLElement | undefined
    if (!strip || !selected) return
    const stripRect = strip.getBoundingClientRect()
    const selectedRect = selected.getBoundingClientRect()
    if (
      selectedRect.left < stripRect.left ||
      selectedRect.right > stripRect.right
    ) {
      strip.scrollTo({
        left:
          strip.scrollLeft +
          selectedRect.left -
          stripRect.left -
          (strip.clientWidth - selectedRect.width) / 2,
      })
    }
  }, [selectedIndex])

  return (
    <>
      <div className="product-gallery">
        <div className="product-gallery-viewport">
          <div
            className="product-gallery-track"
            ref={track}
            role="group"
            aria-label={t('productPhotos', { title })}
            tabIndex={images.length > 1 ? 0 : undefined}
            onScroll={(event) => {
              const target = event.currentTarget
              if (target.clientWidth) {
                setSelectedIndex(
                  Math.max(
                    0,
                    Math.min(
                      slides.length - 1,
                      Math.round(target.scrollLeft / target.clientWidth),
                    ),
                  ),
                )
              }
            }}
            onKeyDown={(event) => {
              if (
                event.altKey ||
                event.ctrlKey ||
                event.metaKey ||
                images.length < 2
              )
                return
              const target = {
                ArrowLeft: selectedIndex - 1,
                ArrowRight: selectedIndex + 1,
                Home: 0,
                End: images.length - 1,
              }[event.key]
              if (target === undefined) return
              event.preventDefault()
              selectImage(target)
            }}
          >
            {slides.map((src, index) => (
              <div
                className="product-gallery-slide"
                key={String(index) + '-' + src}
              >
                {src ? (
                  <button
                    className="gallery-open-photo"
                    type="button"
                    aria-label={t('openPhoto', { current: index + 1 })}
                    onClick={() => openViewer(index)}
                  >
                    <ProductImage
                      src={src}
                      alt={title + ' ' + String(index + 1)}
                      large
                      loading={index === 0 ? 'eager' : 'lazy'}
                    />
                  </button>
                ) : (
                  <ProductImage src={src} alt={title} large />
                )}
              </div>
            ))}
          </div>
          {images.length > 0 && (
            <button
              className="gallery-expand"
              type="button"
              title={t('openPhoto', { current: selectedIndex + 1 })}
              aria-label={t('openPhoto', { current: selectedIndex + 1 })}
              onClick={() => openViewer(selectedIndex)}
            >
              <Maximize2 size={18} />
            </button>
          )}
          {images.length > 1 && (
            <>
              <button
                className="gallery-arrow gallery-arrow-previous"
                type="button"
                title={t('previousPhoto')}
                aria-label={t('previousPhoto')}
                disabled={selectedIndex === 0}
                onClick={() => selectImage(selectedIndex - 1)}
              >
                <ChevronLeft size={20} />
              </button>
              <button
                className="gallery-arrow gallery-arrow-next"
                type="button"
                title={t('nextPhoto')}
                aria-label={t('nextPhoto')}
                disabled={selectedIndex === images.length - 1}
                onClick={() => selectImage(selectedIndex + 1)}
              >
                <ChevronRight size={20} />
              </button>
              <span
                className="gallery-counter"
                role="status"
                aria-label={t('photoPosition', {
                  current: selectedIndex + 1,
                  total: images.length,
                })}
              >
                {selectedIndex + 1} / {images.length}
              </span>
            </>
          )}
        </div>
        {images.length > 1 && (
          <div
            className="product-image-thumbnails"
            ref={thumbnails}
            aria-label={t('productPhotos', { title })}
          >
            {images.map((src, index) => (
              <button
                className={
                  'product-image-thumbnail' +
                  (index === selectedIndex ? ' selected' : '')
                }
                type="button"
                key={src + '-' + index}
                aria-label={t('photoPosition', {
                  current: index + 1,
                  total: images.length,
                })}
                aria-pressed={index === selectedIndex}
                onClick={() => selectImage(index)}
              >
                <img src={src} alt="" loading="lazy" draggable={false} />
              </button>
            ))}
          </div>
        )}
      </div>
      {viewerOpen && (
        <ViewErrorBoundary
          fallback={
            <div className="inline-error" role="alert">
              <AlertTriangle size={20} />
              <span>{t('photoViewerLoadError')}</span>
              <button
                className="icon-button"
                type="button"
                title={t('close')}
                aria-label={t('close')}
                onClick={closeViewer}
              >
                <X size={18} />
              </button>
            </div>
          }
        >
          <Suspense fallback={<LoadingOverlay label={t('loadingPhoto')} />}>
            <PhotoViewer
              images={images}
              title={title}
              index={viewerIndex}
              onClose={closeViewer}
              onIndexChange={selectImage}
            />
          </Suspense>
        </ViewErrorBoundary>
      )}
    </>
  )
}

function CartView({
  cart,
  isLoading,
  isUpdating,
  isClearing,
  error,
  onSetQuantity,
  onClear,
  onCheckout,
  updatingVariantId,
  mutationError,
  errorVariantId,
  onRetryMutation,
  onRetryCart,
  onBrowse,
}: {
  cart: Cart
  isLoading: boolean
  isUpdating: boolean
  isClearing: boolean
  error: string | null
  onSetQuantity: (variantId: string, quantity: number) => void
  onClear: () => void
  onCheckout: () => void
  updatingVariantId?: string
  mutationError: string | null
  errorVariantId?: string
  onRetryMutation: () => void
  onRetryCart: () => void
  onBrowse: () => void
}) {
  const { formatMoney, t } = useI18n()
  if (isLoading) {
    return <Skeletons kind="rows" label={t('loadingCart')} />
  }

  if (error && cart.items.length === 0) {
    return <InlineError message={error} onRetry={onRetryCart} />
  }

  if (cart.items.length === 0) {
    return (
      <>
        <EmptyState
          icon={<ShoppingBag size={26} />}
          title={t('cartEmpty')}
          description={t('cartEmptyDescription')}
        />
        <button
          className="button button-primary button-wide"
          onClick={onBrowse}
        >
          <LayoutGrid size={18} />
          {t('browseCatalog')}
        </button>
      </>
    )
  }

  const total = cart.items.reduce(
    (sum, item) => sum + item.line_total_amount,
    0,
  )
  const currency = cart.items[0]?.currency ?? 'EUR'

  return (
    <section>
      <div className="section-heading">
        <div>
          <p className="eyebrow">{t('cart')}</p>
          <h1>{t('cartItems')}</h1>
        </div>
        <button
          className="text-button danger"
          type="button"
          onClick={onClear}
          disabled={isClearing || isUpdating}
        >
          {isClearing ? (
            <LoaderCircle size={16} className="spin" />
          ) : (
            <Trash2 size={16} />
          )}
          {t('clear')}
        </button>
      </div>
      {error && <InlineError message={error} onRetry={onRetryCart} />}
      {mutationError && !errorVariantId && (
        <InlineError message={mutationError} onRetry={onRetryMutation} />
      )}
      <div className="cart-list">
        {cart.items.map((item) => (
          <CartRow
            item={item}
            key={item.product_variant_id}
            isUpdating={isUpdating || isClearing}
            isChanging={updatingVariantId === item.product_variant_id}
            error={
              errorVariantId === item.product_variant_id ? mutationError : null
            }
            onRetry={onRetryMutation}
            onSetQuantity={onSetQuantity}
          />
        ))}
      </div>
      <div className="cart-checkout-bar">
        <div className="cart-summary">
          <span>{t('cartItems')}</span>
          <strong>{formatMoney(total, currency)}</strong>
        </div>
        <button
          className="button button-primary button-wide"
          type="button"
          onClick={onCheckout}
          disabled={isUpdating || isClearing || error !== null}
        >
          <ClipboardCheck size={18} />
          {t('checkout')}
        </button>
      </div>
    </section>
  )
}

function CartRow({
  item,
  isUpdating,
  onSetQuantity,
  isChanging,
  error,
  onRetry,
}: {
  item: CartItem
  isUpdating: boolean
  onSetQuantity: (variantId: string, quantity: number) => void
  isChanging: boolean
  error: string | null
  onRetry: () => void
}) {
  const { formatMoney, t } = useI18n()
  return (
    <article className="cart-row">
      <ProductImage src={item.image_url} alt={item.product_title} compact />
      <div className="cart-row-main">
        <h2>{item.product_title}</h2>
        <p>{item.variant_title}</p>
        <strong>{formatMoney(item.line_total_amount, item.currency)}</strong>
      </div>
      <div
        className="quantity-control"
        aria-label={t('cartItems') + ': ' + item.product_title}
      >
        <button
          type="button"
          title={t('decreaseQuantity')}
          aria-label={t('decreaseQuantity')}
          disabled={isUpdating}
          onClick={() =>
            onSetQuantity(item.product_variant_id, item.quantity - 1)
          }
        >
          <Minus size={16} />
        </button>
        <span aria-live="polite">
          {isChanging ? (
            <LoaderCircle
              size={16}
              className="spin"
              aria-label={t('updatingCart')}
            />
          ) : (
            item.quantity
          )}
        </span>
        <button
          type="button"
          title={t('increaseQuantity')}
          aria-label={t('increaseQuantity')}
          disabled={
            isUpdating ||
            !item.is_available ||
            item.quantity >= item.available_quantity
          }
          onClick={() =>
            onSetQuantity(item.product_variant_id, item.quantity + 1)
          }
        >
          <Plus size={16} />
        </button>
        <button
          className="cart-remove"
          title={t('removeItem')}
          aria-label={t('removeItem')}
          disabled={isUpdating}
          onClick={() => onSetQuantity(item.product_variant_id, 0)}
        >
          <Trash2 size={16} />
        </button>
      </div>
      {error && (
        <div className="cart-row-error">
          <InlineError message={error} onRetry={onRetry} />
        </div>
      )}
    </article>
  )
}

function CheckoutSheet({
  api,
  cart,
  onClose,
  onCreated,
  draft,
  onSaveDraft,
  attempt,
  onAttemptChange,
}: {
  api: StoreApi
  cart: Cart
  onClose: () => void
  onCreated: (order: CheckoutResponse) => void
  draft: CheckoutValues
  onSaveDraft: (draft: CheckoutValues) => void
  attempt: CheckoutAttempt | null
  onAttemptChange: (attempt: CheckoutAttempt | null) => void
}) {
  const { formatMoney, language, t } = useI18n()
  const queryClient = useQueryClient()
  const checkoutSchema = useMemo(
    () => createCheckoutSchema(t('chooseDelivery')),
    [t],
  )
  const {
    register,
    handleSubmit,
    setError,
    setValue,
    watch,
    getValues,
    formState: { errors, isSubmitting },
  } = useForm<CheckoutValues>({
    resolver: zodResolver(checkoutSchema),
    defaultValues: draft,
  })
  const deliveryMethodsQuery = useQuery({
    queryKey: ['delivery-methods'],
    queryFn: () => api.listDeliveryMethods(),
  })
  const checkoutMutation = useMutation({
    mutationFn: (request: CheckoutAttempt) =>
      api.checkout(request.payload, request.key),
    onSuccess: onCreated,
    onError: (error) => {
      notifyError()
      setError('root', { message: toUserMessage(error, language) })
      if (!isCheckoutOutcomeUncertain(error)) onAttemptChange(null)
      if (error instanceof ApiError && error.status === 409) {
        void queryClient.invalidateQueries({ queryKey: ['cart'] })
        void queryClient.invalidateQueries({ queryKey: ['catalog-products'] })
      }
    },
  })
  const [closeRequested, setCloseRequested] = useState(false)
  const submissionInFlight = useRef(false)
  const requestClose = () => {
    if (checkoutMutation.isPending || isSubmitting) return
    const values = getValues()
    onSaveDraft(values)
    if (values.recipientName || values.recipientPhone || values.address)
      setCloseRequested(true)
    else onClose()
  }
  const selectedDeliveryMethodId = watch('deliveryMethodId')
  const selectedDeliveryMethod = deliveryMethodsQuery.data?.items.find(
    (item) => item.id === selectedDeliveryMethodId,
  )

  useEffect(() => {
    const firstMethod = deliveryMethodsQuery.data?.items[0]
    if (firstMethod && !selectedDeliveryMethodId) {
      setValue('deliveryMethodId', firstMethod.id)
    }
  }, [deliveryMethodsQuery.data, selectedDeliveryMethodId, setValue])

  const onSubmit = async (values: CheckoutValues) => {
    if (submissionInFlight.current) return
    submissionInFlight.current = true
    try {
      if (attempt) {
        try {
          await checkoutMutation.mutateAsync(attempt)
        } catch {
          /* The mutation renders the error. */
        }
        return
      }
      if (!selectedDeliveryMethod) {
        setError('deliveryMethodId', { message: t('chooseDelivery') })
        return
      }

      let delivery: CheckoutRequest['delivery']
      if (selectedDeliveryMethod.kind === 'pickup') {
        delivery = { pickup_point_code: selectedDeliveryMethod.code }
      } else {
        const recipientName = values.recipientName?.trim()
        const recipientPhone = values.recipientPhone?.trim()
        const address = values.address?.trim()
        if (!recipientName || !recipientPhone || !address) {
          if (!recipientName) {
            setError('recipientName', { message: t('recipientRequired') })
          }
          if (!recipientPhone) {
            setError('recipientPhone', { message: t('phoneRequired') })
          }
          if (!address) {
            setError('address', { message: t('addressRequired') })
          }
          return
        }
        delivery = {
          recipient_name: recipientName,
          recipient_phone: recipientPhone,
          address,
        }
      }

      onSaveDraft(values)
      const nextAttempt = createCheckoutAttempt({
        delivery_method_id: selectedDeliveryMethod.id,
        payment_method: 'cash',
        delivery,
      })
      onAttemptChange(nextAttempt)
      try {
        await checkoutMutation.mutateAsync(nextAttempt)
      } catch {
        /* The mutation renders the error. */
      }
    } finally {
      submissionInFlight.current = false
    }
  }

  const itemsTotal = cart.items.reduce(
    (sum, item) => sum + item.line_total_amount,
    0,
  )
  const deliveryAmount = selectedDeliveryMethod?.price_amount ?? 0
  const currency = cart.items[0]?.currency ?? 'EUR'

  return (
    <>
      <Modal
        className="checkout-sheet"
        title={t('checkoutTitle')}
        onClose={requestClose}
      >
        <div className="sheet-header">
          <button
            className="icon-button"
            type="button"
            title={t('back')}
            aria-label={t('back')}
            onClick={requestClose}
            disabled={checkoutMutation.isPending || isSubmitting}
          >
            <ArrowLeft size={20} />
          </button>
          <Brand />
          <button
            className="icon-button"
            type="button"
            title={t('close')}
            aria-label={t('close')}
            onClick={requestClose}
            disabled={checkoutMutation.isPending || isSubmitting}
          >
            <X size={20} />
          </button>
        </div>
        <form className="checkout-form" onSubmit={handleSubmit(onSubmit)}>
          <h1 className="checkout-title">{t('checkoutTitle')}</h1>
          {closeRequested && (
            <div className="discard-confirmation" role="alert">
              <p>{t('closeCheckoutPrompt')}</p>
              <div>
                <button
                  type="button"
                  className="button button-secondary"
                  onClick={() => setCloseRequested(false)}
                >
                  {t('keepEditing')}
                </button>
                <button
                  type="button"
                  className="button button-primary"
                  onClick={() => {
                    onSaveDraft(getValues())
                    onClose()
                  }}
                >
                  {t('close')}
                </button>
              </div>
            </div>
          )}
          {attempt && !checkoutMutation.isPending && (
            <p className="recovery-message" role="status">
              {t('checkoutUncertain')}
            </p>
          )}
          <fieldset disabled={attempt !== null || isSubmitting}>
            <legend>{t('delivery')}</legend>
            {deliveryMethodsQuery.isPending && (
              <LoadingBlock label={t('loadingDelivery')} />
            )}
            {deliveryMethodsQuery.isError && (
              <InlineError
                message={toUserMessage(deliveryMethodsQuery.error, language)}
                onRetry={() => void deliveryMethodsQuery.refetch()}
              />
            )}
            {deliveryMethodsQuery.data && (
              <div className="delivery-list">
                {deliveryMethodsQuery.data.items.map((method) => (
                  <label className="delivery-option" key={method.id}>
                    <input
                      type="radio"
                      value={method.id}
                      {...register('deliveryMethodId')}
                    />
                    <span className="delivery-icon">
                      {method.kind === 'pickup' ? (
                        <MapPin size={19} />
                      ) : (
                        <Truck size={19} />
                      )}
                    </span>
                    <span className="delivery-copy">
                      <strong>{method.title}</strong>
                      {method.description && (
                        <small>{method.description}</small>
                      )}
                    </span>
                    <span>
                      {formatMoney(method.price_amount, method.currency)}
                    </span>
                  </label>
                ))}
              </div>
            )}
            {errors.deliveryMethodId && (
              <small className="field-error">
                {errors.deliveryMethodId.message}
              </small>
            )}
          </fieldset>

          {selectedDeliveryMethod &&
            selectedDeliveryMethod.kind !== 'pickup' && (
              <fieldset
                className="recipient-fields"
                disabled={attempt !== null || isSubmitting}
              >
                <legend>{t('recipient')}</legend>
                <label className="field">
                  <span>{t('name')}</span>
                  <input autoComplete="name" {...register('recipientName')} />
                  {errors.recipientName && (
                    <small className="field-error">
                      {errors.recipientName.message}
                    </small>
                  )}
                </label>
                <label className="field">
                  <span>{t('phone')}</span>
                  <input
                    inputMode="tel"
                    autoComplete="tel"
                    {...register('recipientPhone')}
                  />
                  {errors.recipientPhone && (
                    <small className="field-error">
                      {errors.recipientPhone.message}
                    </small>
                  )}
                </label>
                <label className="field">
                  <span>{t('address')}</span>
                  <textarea
                    rows={3}
                    autoComplete="street-address"
                    {...register('address')}
                  />
                  {errors.address && (
                    <small className="field-error">
                      {errors.address.message}
                    </small>
                  )}
                </label>
              </fieldset>
            )}

          <fieldset>
            <legend>{t('payment')}</legend>
            <div className="payment-list">
              <div className="payment-option">
                <span>
                  <Banknote size={19} />
                </span>
                <span>
                  <strong>{t('cash')}</strong>
                  <small>{t('cashDescription')}</small>
                </span>
              </div>
            </div>
          </fieldset>

          <div className="checkout-total">
            <span>{t('cartItems')}</span>
            <strong>{formatMoney(itemsTotal, currency)}</strong>
            <span>{t('delivery')}</span>
            <strong>{formatMoney(deliveryAmount, currency)}</strong>
            <span className="checkout-total-final">{t('total')}</span>
            <strong className="checkout-total-final">
              {formatMoney(itemsTotal + deliveryAmount, currency)}
            </strong>
          </div>
          {errors.root && <p className="form-error">{errors.root.message}</p>}
          <button
            className="button button-primary button-wide"
            type="submit"
            disabled={
              checkoutMutation.isPending ||
              isSubmitting ||
              (!attempt &&
                (deliveryMethodsQuery.isPending ||
                  !selectedDeliveryMethod ||
                  cart.items.length === 0))
            }
          >
            {checkoutMutation.isPending ? (
              <LoaderCircle className="spin" size={18} />
            ) : (
              <Check size={18} />
            )}
            {t(attempt ? 'retryCheckout' : 'confirmOrder')}
          </button>
        </form>
      </Modal>
    </>
  )
}

function OrdersView({ api }: { api: StoreApi }) {
  const { formatMoney, language, orderStatus, paymentMethod, t } = useI18n()
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const ordersQuery = useInfiniteQuery({
    queryKey: ['orders', 'pages'],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.listOrders({ limit: 20, offset: pageParam }),
    getNextPageParam: (page) =>
      page.items.length === page.limit ? page.offset + page.limit : undefined,
    refetchInterval: (query) =>
      canRefreshOrders(query.state.error) ? 15_000 : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  })
  useResumeRefresh(ordersQuery.refetch)
  const orders = [
    ...new Map(
      ordersQuery.data?.pages
        .flatMap((page) => page.items)
        .map((order) => [order.id, order]) ?? [],
    ).values(),
  ]

  if (ordersQuery.isPending) {
    return <Skeletons kind="rows" label={t('loadingOrders')} />
  }

  if (ordersQuery.isError && !ordersQuery.data) {
    return (
      <InlineError
        message={toUserMessage(ordersQuery.error, language)}
        onRetry={() => void ordersQuery.refetch()}
      />
    )
  }

  if (orders.length === 0) {
    return (
      <EmptyState
        icon={<ReceiptText size={26} />}
        title={t('ordersEmpty')}
        description={t('ordersEmptyDescription')}
      />
    )
  }

  return (
    <>
      <section>
        <div className="section-heading">
          <div>
            <p className="eyebrow">{t('history')}</p>
            <h1>{t('orders')}</h1>
          </div>
          <button
            className="icon-button"
            title={t('refresh')}
            aria-label={t('refresh')}
            disabled={ordersQuery.isFetching}
            onClick={() => void ordersQuery.refetch()}
          >
            <RefreshCw
              size={18}
              className={ordersQuery.isFetching ? 'spin' : ''}
            />
          </button>
        </div>
        {ordersQuery.isError && (
          <InlineError
            message={toUserMessage(ordersQuery.error, language)}
            onRetry={() => void ordersQuery.refetch()}
          />
        )}
        <p className="orders-update-time">
          {t('orderUpdatedAt', {
            date: new Date(ordersQuery.dataUpdatedAt).toLocaleTimeString(
              language,
              { hour: '2-digit', minute: '2-digit' },
            ),
          })}
        </p>
        <div className="order-list">
          {orders.map((order) => {
            return (
              <button
                type="button"
                className="order-row"
                key={order.id}
                onClick={() => setSelectedId(order.id)}
                aria-label={t('orderDetails') + ': ' + shortId(order.id)}
              >
                <div className="order-row-header">
                  <div>
                    <span className="order-id">
                      {t('order', { id: shortId(order.id) })}
                    </span>
                    <h2>{formatMoney(order.total_amount, order.currency)}</h2>
                    <p>
                      {t('orderCreatedAt', {
                        date: formatOrderDate(order.created_at, language),
                      })}
                    </p>
                  </div>
                  <span className={'status-pill status-' + order.status}>
                    {orderStatus(order.status)}
                  </span>
                </div>
                <div className="order-details">
                  <span>
                    <MapPin size={15} />
                    {order.delivery.method_title}
                  </span>
                  <span>
                    {order.payment_method === 'cash' ? (
                      <Banknote size={15} />
                    ) : (
                      <CreditCard size={15} />
                    )}
                    {paymentMethod(order.payment_method)}
                  </span>
                </div>
                {order.delivery.tracking_number && (
                  <p className="tracking-number">
                    {t('trackingNumber', {
                      number: order.delivery.tracking_number,
                    })}
                  </p>
                )}
              </button>
            )
          })}
        </div>
        {ordersQuery.hasNextPage && (
          <button
            className="button button-secondary catalog-load-more"
            disabled={ordersQuery.isFetching}
            onClick={() => void ordersQuery.fetchNextPage()}
          >
            <Plus size={18} />
            {t('loadMoreOrders')}
          </button>
        )}
      </section>
      {selectedId && (
        <OrderDetailsSheet
          api={api}
          orderId={selectedId}
          onClose={() => setSelectedId(null)}
        />
      )}
    </>
  )
}

function canRefreshOrders(error: unknown): boolean {
  return (
    document.visibilityState === 'visible' &&
    !(error instanceof ApiError && [401, 403, 429].includes(error.status))
  )
}

function useResumeRefresh(refetch: () => Promise<unknown>) {
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === 'visible') void refetch()
    }
    document.addEventListener('visibilitychange', refresh)
    window.Telegram?.WebApp.onEvent?.('activated', refresh)
    return () => {
      document.removeEventListener('visibilitychange', refresh)
      window.Telegram?.WebApp.offEvent?.('activated', refresh)
    }
  }, [refetch])
}

function formatOrderDate(value: string, language: AppLanguage) {
  return new Intl.DateTimeFormat(language, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(value))
}

function OrderDetailsSheet({
  api,
  orderId,
  onClose,
}: {
  api: StoreApi
  orderId: string
  onClose: () => void
}) {
  const { t, language, formatMoney, orderStatus, paymentMethod } = useI18n()
  const query = useQuery({
    queryKey: ['order', orderId],
    queryFn: () => api.getOrder(orderId),
    refetchInterval: (state) =>
      canRefreshOrders(state.state.error) ? 15_000 : false,
    refetchOnWindowFocus: true,
    refetchIntervalInBackground: false,
  })
  useResumeRefresh(query.refetch)
  const order = query.data
  const deliveryStatus = (status: CustomerOrder['delivery']['status']) =>
    t(
      (
        {
          pending: 'deliveryPending',
          ready: 'deliveryReady',
          shipped: 'deliveryShipped',
          delivered: 'deliveryDelivered',
          canceled: 'deliveryCanceled',
        } as const
      )[status],
    )
  return (
    <Modal className="order-sheet" title={t('orderDetails')} onClose={onClose}>
      <div className="sheet-header">
        <button
          className="icon-button"
          title={t('refresh')}
          aria-label={t('refresh')}
          disabled={query.isFetching}
          onClick={() => void query.refetch()}
        >
          <RefreshCw size={18} className={query.isFetching ? 'spin' : ''} />
        </button>
        <Brand />
        <button
          className="icon-button"
          title={t('close')}
          aria-label={t('close')}
          onClick={onClose}
        >
          <X size={20} />
        </button>
      </div>
      <div className="sheet-content">
        {query.isPending && (
          <Skeletons kind="rows" label={t('loadingOrders')} />
        )}
        {query.isError && (
          <InlineError
            message={toUserMessage(query.error, language)}
            onRetry={() => void query.refetch()}
          />
        )}
        {order && (
          <>
            <p className="eyebrow">{t('order', { id: shortId(order.id) })}</p>
            <h1>{t('orderDetails')}</h1>
            <p className="product-description">
              {t('orderCreatedAt', {
                date: formatOrderDate(order.created_at, language),
              })}
            </p>
            <dl className="order-status-grid">
              <div>
                <dt>{t('orderState')}</dt>
                <dd>
                  <span className={'status-pill status-' + order.status}>
                    {orderStatus(order.status)}
                  </span>
                </dd>
              </div>
              <div>
                <dt>{t('delivery')}</dt>
                <dd>{deliveryStatus(order.delivery.status)}</dd>
              </div>
              <div>
                <dt>{paymentMethod(order.payment_method)}</dt>
                <dd>
                  {t(
                    order.payment?.status === 'succeeded'
                      ? 'paid'
                      : order.payment?.status === 'refunded'
                        ? 'refunded'
                        : order.payment?.status === 'failed'
                          ? 'paymentFailed'
                          : order.payment?.status === 'canceled'
                            ? 'paymentCanceled'
                            : 'paymentPending',
                  )}
                </dd>
              </div>
            </dl>
            <h2 className="order-section-title">{t('orderItems')}</h2>
            <div className="order-items">
              {order.items.map((item, index) => (
                <div
                  className="order-item"
                  key={item.product_variant_id + '-' + index}
                >
                  <div>
                    <strong>{item.product_title}</strong>
                    <p>{item.variant_title}</p>
                    <small>
                      {item.quantity} ×{' '}
                      {formatMoney(item.unit_price_amount, item.currency)}
                    </small>
                  </div>
                  <strong>
                    {formatMoney(item.line_total_amount, item.currency)}
                  </strong>
                </div>
              ))}
            </div>
            <h2 className="order-section-title">{t('delivery')}</h2>
            <p className="product-description">{order.delivery.method_title}</p>
            {order.delivery.pickup_point_code && (
              <p className="product-description">
                {order.delivery.pickup_point_code}
              </p>
            )}
            {order.delivery.tracking_number && (
              <p className="tracking-number">
                {t('trackingNumber', {
                  number: order.delivery.tracking_number,
                })}
              </p>
            )}
            <div className="checkout-total">
              <span>{t('cartItems')}</span>
              <strong>
                {formatMoney(order.items_total_amount, order.currency)}
              </strong>
              <span>{t('delivery')}</span>
              <strong>
                {formatMoney(order.delivery_amount, order.currency)}
              </strong>
              <span className="checkout-total-final">{t('total')}</span>
              <strong className="checkout-total-final">
                {formatMoney(order.total_amount, order.currency)}
              </strong>
            </div>
          </>
        )}
      </div>
    </Modal>
  )
}

function Skeletons({
  kind,
  label,
}: {
  kind: 'catalog' | 'rows'
  label: string
}) {
  return (
    <div role="status" aria-label={label} aria-busy="true">
      <span className="sr-only">{label}</span>
      <div
        className={
          kind === 'catalog' ? 'product-grid skeleton-grid' : 'skeleton-rows'
        }
        aria-hidden="true"
      >
        {Array.from({ length: kind === 'catalog' ? 4 : 3 }, (_, i) => (
          <div
            className={kind === 'catalog' ? 'skeleton-card' : 'skeleton-row'}
            key={i}
          >
            {kind === 'catalog' && <div className="skeleton-image" />}
            <div className="skeleton-lines">
              <i />
              <i />
              <i />
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

function ProductImage({
  src,
  alt,
  compact = false,
  large = false,
  loading,
}: {
  src: string | null | undefined
  alt: string
  compact?: boolean
  large?: boolean
  loading?: 'eager' | 'lazy'
}) {
  const { t } = useI18n()
  const [failed, setFailed] = useState(false)
  const className = [
    'product-image',
    compact ? 'compact' : '',
    large ? 'large' : '',
  ]
    .filter(Boolean)
    .join(' ')

  if (src && !failed) {
    return (
      <img
        className={className}
        src={src}
        alt={alt}
        loading={loading}
        draggable={false}
        onError={() => setFailed(true)}
      />
    )
  }

  return (
    <div
      className={className + ' product-image-placeholder'}
      aria-label={alt + ': ' + t('imageUnavailable')}
      role="img"
    >
      <Package size={large ? 36 : 26} />
    </div>
  )
}

function TabButton({
  icon,
  label,
  active,
  onClick,
  badge,
}: {
  icon: React.ReactNode
  label: string
  active: boolean
  onClick: () => void
  badge?: number
}) {
  return (
    <button
      className={'tab-button' + (active ? ' active' : '')}
      type="button"
      aria-current={active ? 'page' : undefined}
      onClick={onClick}
    >
      <span className="tab-icon">
        {icon}
        {badge ? <i>{badge}</i> : null}
      </span>
      <span
        className={
          label.length > 8 ? 'tab-label tab-label-compact' : 'tab-label'
        }
      >
        {label}
      </span>
    </button>
  )
}

function LoadingScreen({ label }: { label: string }) {
  return (
    <main className="status-page loading-screen">
      <Brand className="entry-brand" />
      <LoadingIndicator label={label} />
    </main>
  )
}

function StatusScreen({
  icon,
  title,
  description,
  actionLabel,
  onAction,
}: {
  icon: React.ReactNode
  title: string
  description: string
  actionLabel?: string
  onAction?: () => void
}) {
  return (
    <main className="status-page">
      <Brand className="entry-brand" />
      <div className="status-icon">{icon}</div>
      <h1>{title}</h1>
      <p>{description}</p>
      {actionLabel && onAction && (
        <button
          className="button button-primary"
          type="button"
          onClick={onAction}
        >
          <RefreshCw size={18} />
          {actionLabel}
        </button>
      )}
    </main>
  )
}

function LoadingBlock({ label }: { label: string }) {
  return (
    <div className="loading-block">
      <LoadingIndicator label={label} compact />
    </div>
  )
}

function LoadingOverlay({ label }: { label: string }) {
  return (
    <div
      className="loading-overlay"
      role="status"
      aria-live="polite"
      aria-label={label}
    >
      <div className="loading-overlay-panel">
        <LoadingIndicator label={label} />
      </div>
    </div>
  )
}

function LoadingIndicator({
  label,
  compact = false,
}: {
  label: string
  compact?: boolean
}) {
  return (
    <div className={'loading-indicator' + (compact ? ' compact' : '')}>
      {compact ? (
        <LoaderCircle className="spin" size={20} aria-hidden="true" />
      ) : (
        <img
          className="loading-brand-mark"
          src="/veyro-icon.svg"
          alt=""
          width={56}
          height={56}
        />
      )}
      <span className="loading-track" aria-hidden="true">
        <i />
      </span>
      <span>{label}</span>
    </div>
  )
}

function InlineError({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  const { t } = useI18n()
  return (
    <div className="inline-error" role="alert">
      <AlertTriangle size={20} />
      <span>{message}</span>
      {onRetry && (
        <button
          className="icon-button"
          type="button"
          title={t('retry')}
          aria-label={t('retry')}
          onClick={onRetry}
        >
          <RefreshCw size={18} />
        </button>
      )}
    </div>
  )
}

function EmptyState({
  icon,
  title,
  description,
}: {
  icon: React.ReactNode
  title: string
  description: string
}) {
  return (
    <div className="empty-state">
      <div className="empty-icon">{icon}</div>
      <h1>{title}</h1>
      <p>{description}</p>
    </div>
  )
}

function shortId(value: string): string {
  return value.slice(0, 8).toUpperCase()
}

function toUserMessage(error: unknown, language: AppLanguage = 'ru'): string {
  const { t } = fallbackTranslator(language)

  if (error instanceof ApiError) {
    if (error.status === 401) {
      return t('sessionExpired')
    }
    if (error.status === 403) {
      return t('accessNotConfirmed')
    }
    if (error.status === 429) {
      return t('tooManyAttempts')
    }
    if (
      [
        'Product variant is unavailable',
        'Requested quantity exceeds available stock',
      ].includes(error.message)
    )
      return t('itemUnavailable')
    if (
      [
        'Cart is empty',
        'Cart contains unavailable items',
        'Delivery method is unavailable',
        'Checkout currencies do not match',
      ].includes(error.message)
    )
      return t('checkoutConflict')
    if (error.status >= 500 || error.status === 0) {
      return t('serviceUnavailable')
    }
    return error.message
  }

  if (error instanceof Error) {
    return error.message
  }

  return t('unknownError')
}

export default App
