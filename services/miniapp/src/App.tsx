import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  AlertTriangle,
  ArrowLeft,
  Bell,
  BadgeCheck,
  LibraryBig,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleX,
  ClipboardCheck,
  CreditCard,
  ExternalLink,
  Headphones,
  Languages,
  LoaderCircle,
  LockKeyhole,
  MapPin,
  MessageSquareText,
  Package,
  Plus,
  ReceiptText,
  RefreshCw,
  Settings,
  ShieldCheck,
  ShoppingBag,
  BookOpen,
  Trash2,
  Truck,
  UserRound,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'
import { useForm } from 'react-hook-form'
import { z } from 'zod'
import { ApiClient, ApiError, type StoreApi } from './lib/api'
import { DemoApi } from './lib/demo-api'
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
  PaymentMethod,
  PreferredLanguage,
} from './lib/types'
import './App.css'

type View = 'catalog' | 'cart' | 'orders'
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
  paymentMethod: z.enum(['cash', 'crypto']),
  })
}

type AccessCodeValues = { accessCode: string }
type CheckoutValues = {
  deliveryMethodId: string
  recipientName?: string
  recipientPhone?: string
  address?: string
  paymentMethod: PaymentMethod
}

function App() {
  const isPreview = import.meta.env.DEV && import.meta.env.VITE_DEMO_MODE === 'true'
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
        description={toUserMessage(userQuery.error, bootstrapTranslator.language)}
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
  const accessCodeSchema = useMemo(() => createAccessCodeSchema(t('invalidAccessCode')), [t])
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
        <div className="access-mark" aria-hidden="true">
          <LockKeyhole size={28} />
        </div>
        <p className="eyebrow">MARKJANE</p>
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
      {redeemMutation.isPending && <LoadingOverlay label={t('activatingAccess')} />}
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
  const [view, setView] = useState<View>('catalog')
  const [selectedProduct, setSelectedProduct] = useState<CatalogProduct | null>(null)
  const [isCheckoutOpen, setCheckoutOpen] = useState(false)
  const [isSettingsOpen, setSettingsOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const openSettings = useCallback(() => setSettingsOpen(true), [])
  const hasNativeSettingsButton = supportsTelegramSettingsButton()
  const cartQuery = useQuery({
    queryKey: ['cart'],
    queryFn: () => api.getCart(),
  })
  const cart = cartQuery.data ?? { cart_id: null, items: [] }
  const updateCartMutation = useMutation({
    mutationFn: ({ variantId, quantity }: { variantId: string; quantity: number }) =>
      api.setCartItemQuantity(variantId, quantity),
    onSuccess: (nextCart) => {
      queryClient.setQueryData(['cart'], nextCart)
      notifySuccess()
    },
    onError: () => notifyError(),
  })
  const clearCartMutation = useMutation({
    mutationFn: () => api.clearCart(),
    onSuccess: () => {
      queryClient.setQueryData<Cart>(['cart'], { cart_id: null, items: [] })
      notifySuccess()
    },
    onError: () => notifyError(),
  })
  const cartQuantity = cart.items.reduce((sum, item) => sum + item.quantity, 0)

  useEffect(() => {
    if (!hasNativeSettingsButton) {
      return undefined
    }

    return setupTelegramSettingsButton(openSettings)
  }, [hasNativeSettingsButton, openSettings])

  const setItemQuantity = (variantId: string, quantity: number) => {
    updateCartMutation.mutate({ variantId, quantity })
  }

  const handleCheckoutCreated = (order: CheckoutResponse) => {
    void queryClient.invalidateQueries({ queryKey: ['cart'] })
    void queryClient.invalidateQueries({ queryKey: ['orders'] })
    setCheckoutOpen(false)
    setView('orders')
    setNotice(t('order', { id: shortId(order.id) }) + ' ' + t('pendingReview'))
    notifySuccess()
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand-block">
          <p className="brand">
            <BookOpen size={17} aria-hidden="true" />
            <span>MARKJANE</span>
          </p>
          <p className="greeting">
            {firstName ? t('greeting', { name: firstName }) : t('personalShop')}
          </p>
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

      {notice && (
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
      )}

      <main className="content">
        {view === 'catalog' && (
          <CatalogView api={api} cart={cart} onSelectProduct={setSelectedProduct} />
        )}
        {view === 'cart' && (
          <CartView
            cart={cart}
            isLoading={cartQuery.isPending}
            isUpdating={updateCartMutation.isPending}
            isClearing={clearCartMutation.isPending}
            error={cartQuery.isError ? toUserMessage(cartQuery.error, language) : null}
            onSetQuantity={setItemQuantity}
            onClear={() => clearCartMutation.mutate()}
            onCheckout={() => setCheckoutOpen(true)}
          />
        )}
        {view === 'orders' && <OrdersView api={api} />}
      </main>

      <nav className="tabbar" aria-label={t('catalog') + ', ' + t('cart') + ', ' + t('orders')}>
        <TabButton
          icon={<Package size={20} />}
          label={t('catalog')}
          active={view === 'catalog'}
          onClick={() => setView('catalog')}
        />
        <TabButton
          icon={<ShoppingBag size={20} />}
          label={t('cart')}
          active={view === 'cart'}
          onClick={() => setView('cart')}
          badge={cartQuantity}
        />
        <TabButton
          icon={<ReceiptText size={20} />}
          label={t('orders')}
          active={view === 'orders'}
          onClick={() => setView('orders')}
        />
      </nav>

      {selectedProduct && (
        <ProductSheet
          key={selectedProduct.id}
          product={selectedProduct}
          cart={cart}
          isUpdating={updateCartMutation.isPending}
          onClose={() => setSelectedProduct(null)}
          onSetQuantity={setItemQuantity}
        />
      )}
      {isCheckoutOpen && (
        <CheckoutSheet
          api={api}
          cart={cart}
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
      {(updateCartMutation.isPending || clearCartMutation.isPending) && (
        <LoadingOverlay
          label={t(updateCartMutation.isPending ? 'updatingCart' : 'clearingCart')}
        />
      )}
    </div>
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
    languageOptions.find((option) => option.code === language)?.label ?? language.toUpperCase()
  const supportUrl = import.meta.env.VITE_SUPPORT_URL?.trim() || null
  const feedbackUrl = import.meta.env.VITE_FEEDBACK_URL?.trim() || null
  const hasNativeBackButton = supportsTelegramBackButton()
  const updateLanguageMutation = useMutation({
    mutationFn: (nextLanguage: PreferredLanguage) => api.updatePreferredLanguage(nextLanguage),
    onSuccess: (updatedUser) => {
      onUpdated(updatedUser)
      setView('account')
      setStatusMessage(fallbackTranslator(updatedUser.preferred_language).t('languageSaved'))
      notifySuccess()
    },
    onError: notifyError,
  })
  const updateNotificationsMutation = useMutation({
    mutationFn: (enabled: boolean) => api.updateOrderNotifications(enabled),
    onSuccess: (updatedUser) => {
      onUpdated(updatedUser)
      setStatusMessage(
        fallbackTranslator(updatedUser.preferred_language).t('notificationsSaved'),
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

  const openConfiguredLink = (url: string | null, unavailableMessage: string) => {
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
      <div className="sheet-backdrop" role="presentation" onMouseDown={onClose}>
        <section
          className="sheet settings-sheet"
          role="dialog"
          aria-modal="true"
          aria-label={t('settings')}
          onMouseDown={(event) => event.stopPropagation()}
        >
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
            <h1>{title}</h1>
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
                </SettingsGroup>
                <SettingsGroup title={t('helpSection')}>
                  <SettingsMenuRow
                    icon={<Headphones size={21} />}
                    title={t('support')}
                    description={t('supportDescription')}
                    external
                    onClick={() => openConfiguredLink(supportUrl, t('supportUnavailable'))}
                  />
                  <SettingsMenuRow
                    icon={<MessageSquareText size={21} />}
                    title={t('feedback')}
                    description={t('feedbackDescription')}
                    external
                    onClick={() => openConfiguredLink(feedbackUrl, t('feedbackUnavailable'))}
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
                <p className="settings-page-description">{t('interfaceLanguageDescription')}</p>
                <div className="settings-list language-list">
                  {languageOptions.map((option) => (
                    <button
                      className={
                        'settings-language-row' +
                        (option.code === language ? ' selected' : '')
                      }
                      type="button"
                      key={option.code}
                      disabled={updateLanguageMutation.isPending || option.code === language}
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
        </section>
      </div>
      {updateLanguageMutation.isPending && <LoadingOverlay label={t('savingLanguage')} />}
    </>
  )
}

function SettingsGroup({ title, children }: { title: string; children: ReactNode }) {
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
}: {
  api: StoreApi
  cart: Cart
  onSelectProduct: (product: CatalogProduct) => void
}) {
  const { language, t } = useI18n()
  const catalogQuery = useQuery({
    queryKey: ['catalog-products'],
    queryFn: () => api.listProducts(),
  })

  if (catalogQuery.isPending) {
    return <LoadingBlock label={t('loadingCatalog')} />
  }

  if (catalogQuery.isError) {
    return (
      <InlineError
        message={toUserMessage(catalogQuery.error, language)}
        onRetry={() => void catalogQuery.refetch()}
      />
    )
  }

  if (catalogQuery.data.items.length === 0) {
    return (
      <EmptyState
        icon={<Package size={26} />}
        title={t('catalogEmpty')}
        description={t('catalogEmptyDescription')}
      />
    )
  }

  const cartQuantities = new Map(
    cart.items.map((item) => [item.product_variant_id, item.quantity]),
  )

  return (
    <section>
      <div className="section-heading">
        <div>
          <p className="eyebrow">{t('catalog')}</p>
          <h1>{t('devices')}</h1>
        </div>
        <span className="catalog-count">{catalogQuery.data.items.length}</span>
      </div>
      <div className="product-grid">
        {catalogQuery.data.items.map((product) => (
          <ProductCard
            key={product.id}
            product={product}
            cartQuantities={cartQuantities}
            onClick={() => onSelectProduct(product)}
          />
        ))}
      </div>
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
  const purchasableVariants = product.variants.filter((variant) => variant.is_available)
  const price = Math.min(...product.variants.map((variant) => variant.price_amount))
  const currency = product.variants[0]?.currency ?? 'EUR'
  const inCart = product.variants.reduce(
    (quantity, variant) => quantity + (cartQuantities.get(variant.id) ?? 0),
    0,
  )
  const image = product.images[0]?.image_url ?? product.variants[0]?.images[0]?.image_url

  return (
    <button className="product-card" type="button" onClick={onClick}>
      <ProductImage src={image} alt={product.title} />
      <div className="product-card-body">
        <div className="product-card-topline">
          <span className={product.is_available ? 'availability available' : 'availability'}>
            {product.is_available ? t('inStock') : t('outOfStock')}
          </span>
          {inCart > 0 && <span className="in-cart">{t('inCart', { quantity: inCart })}</span>}
        </div>
        <h2>{product.title}</h2>
        <p className="product-meta">
          {purchasableVariants.length > 0
            ? String(purchasableVariants.length) + ' ' + variants(purchasableVariants.length)
            : t('unavailable')}
        </p>
        <strong>{formatMoney(price, currency)}</strong>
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
}: {
  product: CatalogProduct
  cart: Cart
  isUpdating: boolean
  onClose: () => void
  onSetQuantity: (variantId: string, quantity: number) => void
}) {
  const { formatMoney, t } = useI18n()
  const initialVariant =
    product.variants.find((variant) => variant.is_available) ?? product.variants[0]
  const [selectedVariantId, setSelectedVariantId] = useState(initialVariant?.id ?? '')
  const [selectedImageIndex, setSelectedImageIndex] = useState(0)
  const selectedVariant =
    product.variants.find((variant) => variant.id === selectedVariantId) ?? initialVariant
  const cartQuantity =
    cart.items.find((item) => item.product_variant_id === selectedVariant?.id)?.quantity ?? 0
  const variantImageUrls = selectedVariant?.images.map((image) => image.image_url) ?? []
  const imageUrls =
    variantImageUrls.length > 0
      ? variantImageUrls
      : product.images.map((image) => image.image_url)
  const image = imageUrls[selectedImageIndex] ?? imageUrls[0]
  const nextQuantity = cartQuantity > 0 ? cartQuantity + 1 : 1

  if (!selectedVariant) {
    return null
  }

  return (
    <div className="sheet-backdrop" role="presentation" onMouseDown={onClose}>
      <section
        className="sheet product-sheet"
        role="dialog"
        aria-modal="true"
        aria-label={product.title}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="sheet-header">
          <button
            className="icon-button"
            type="button"
            title={t('back')}
            aria-label={t('back')}
            onClick={onClose}
          >
            <ArrowLeft size={20} />
          </button>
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
        <div className="product-gallery">
          <ProductImage src={image} alt={product.title} large />
          {imageUrls.length > 1 && (
            <div className="product-image-thumbnails" aria-label={product.title}>
              {imageUrls.map((imageUrl, index) => (
                <button
                  className={
                    'product-image-thumbnail' +
                    (index === selectedImageIndex ? ' selected' : '')
                  }
                  type="button"
                  key={imageUrl + '-' + String(index)}
                  aria-label={product.title + ' ' + String(index + 1)}
                  aria-pressed={index === selectedImageIndex}
                  onClick={() => setSelectedImageIndex(index)}
                >
                  <img src={imageUrl} alt="" />
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="sheet-content">
          <span className={product.is_available ? 'availability available' : 'availability'}>
            {product.is_available ? t('inStock') : t('outOfStock')}
          </span>
          <h1>{product.title}</h1>
          {product.description && <p className="product-description">{product.description}</p>}
          <fieldset className="variant-fieldset">
            <legend>{t('variant')}</legend>
            <div className="variant-list">
              {product.variants.map((variant) => (
                <button
                  className={
                    'variant-option' + (variant.id === selectedVariant.id ? ' selected' : '')
                  }
                  type="button"
                  key={variant.id}
                  onClick={() => {
                    setSelectedVariantId(variant.id)
                    setSelectedImageIndex(0)
                  }}
                  disabled={!variant.is_available}
                >
                  <span>
                    <strong>{variant.title}</strong>
                    <small>
                      {variant.is_available
                        ? t('remaining', { quantity: variant.available_quantity })
                        : t('outOfStock')}
                    </small>
                  </span>
                  <span>{formatMoney(variant.price_amount, variant.currency)}</span>
                </button>
              ))}
            </div>
          </fieldset>
          <div className="product-action">
            <div>
              <span>{t('price')}</span>
              <strong>{formatMoney(selectedVariant.price_amount, selectedVariant.currency)}</strong>
            </div>
            <button
              className="button button-primary"
              type="button"
              disabled={!selectedVariant.is_available || isUpdating}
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
      </section>
    </div>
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
}: {
  cart: Cart
  isLoading: boolean
  isUpdating: boolean
  isClearing: boolean
  error: string | null
  onSetQuantity: (variantId: string, quantity: number) => void
  onClear: () => void
  onCheckout: () => void
}) {
  const { formatMoney, t } = useI18n()
  if (isLoading) {
    return <LoadingBlock label={t('loadingCart')} />
  }

  if (error) {
    return <InlineError message={error} />
  }

  if (cart.items.length === 0) {
    return (
      <EmptyState
        icon={<ShoppingBag size={26} />}
        title={t('cartEmpty')}
        description={t('cartEmptyDescription')}
      />
    )
  }

  const total = cart.items.reduce((sum, item) => sum + item.line_total_amount, 0)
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
          <Trash2 size={16} />
          {t('clear')}
        </button>
      </div>
      <div className="cart-list">
        {cart.items.map((item) => (
          <CartRow
            item={item}
            key={item.product_variant_id}
            isUpdating={isUpdating}
            onSetQuantity={onSetQuantity}
          />
        ))}
      </div>
      <div className="cart-summary">
        <span>{t('cartItems')}</span>
        <strong>{formatMoney(total, currency)}</strong>
      </div>
      <button className="button button-primary button-wide" type="button" onClick={onCheckout}>
        <ClipboardCheck size={18} />
        {t('checkout')}
      </button>
    </section>
  )
}

function CartRow({
  item,
  isUpdating,
  onSetQuantity,
}: {
  item: CartItem
  isUpdating: boolean
  onSetQuantity: (variantId: string, quantity: number) => void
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
      <div className="quantity-control" aria-label={t('cartItems') + ': ' + item.product_title}>
        <button
          type="button"
          title={t('decreaseQuantity')}
          aria-label={t('decreaseQuantity')}
          disabled={isUpdating}
          onClick={() => onSetQuantity(item.product_variant_id, item.quantity - 1)}
        >
          −
        </button>
        <span>{item.quantity}</span>
        <button
          type="button"
          title={t('increaseQuantity')}
          aria-label={t('increaseQuantity')}
          disabled={isUpdating || !item.is_available || item.quantity >= item.available_quantity}
          onClick={() => onSetQuantity(item.product_variant_id, item.quantity + 1)}
        >
          +
        </button>
      </div>
    </article>
  )
}

function CheckoutSheet({
  api,
  cart,
  onClose,
  onCreated,
}: {
  api: StoreApi
  cart: Cart
  onClose: () => void
  onCreated: (order: CheckoutResponse) => void
}) {
  const { formatMoney, language, t } = useI18n()
  const checkoutSchema = useMemo(() => createCheckoutSchema(t('chooseDelivery')), [t])
  const {
    register,
    handleSubmit,
    setError,
    setValue,
    watch,
    formState: { errors },
  } = useForm<CheckoutValues>({
    resolver: zodResolver(checkoutSchema),
    defaultValues: { deliveryMethodId: '', paymentMethod: 'crypto' },
  })
  const deliveryMethodsQuery = useQuery({
    queryKey: ['delivery-methods'],
    queryFn: () => api.listDeliveryMethods(),
  })
  const checkoutMutation = useMutation({
    mutationFn: (payload: CheckoutRequest) => api.checkout(payload),
    onSuccess: onCreated,
    onError: (error) => {
      notifyError()
      setError('root', { message: toUserMessage(error, language) })
    },
  })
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

  const onSubmit = (values: CheckoutValues) => {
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

    checkoutMutation.mutate({
      delivery_method_id: selectedDeliveryMethod.id,
      payment_method: values.paymentMethod,
      delivery,
    })
  }

  const itemsTotal = cart.items.reduce((sum, item) => sum + item.line_total_amount, 0)
  const deliveryAmount = selectedDeliveryMethod?.price_amount ?? 0
  const currency = cart.items[0]?.currency ?? 'EUR'

  return (
    <>
      <div className="sheet-backdrop" role="presentation" onMouseDown={onClose}>
      <section
        className="sheet checkout-sheet"
        role="dialog"
        aria-modal="true"
        aria-label={t('checkoutTitle')}
        onMouseDown={(event) => event.stopPropagation()}
      >
        <div className="sheet-header">
          <h1>{t('checkoutTitle')}</h1>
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
        <form className="checkout-form" onSubmit={handleSubmit(onSubmit)}>
          <fieldset>
            <legend>{t('delivery')}</legend>
            {deliveryMethodsQuery.isPending && <LoadingBlock label={t('loadingDelivery')} />}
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
                    <input type="radio" value={method.id} {...register('deliveryMethodId')} />
                    <span className="delivery-icon">
                      {method.kind === 'pickup' ? <MapPin size={19} /> : <Truck size={19} />}
                    </span>
                    <span className="delivery-copy">
                      <strong>{method.title}</strong>
                      {method.description && <small>{method.description}</small>}
                    </span>
                    <span>{formatMoney(method.price_amount, method.currency)}</span>
                  </label>
                ))}
              </div>
            )}
            {errors.deliveryMethodId && (
              <small className="field-error">{errors.deliveryMethodId.message}</small>
            )}
          </fieldset>

          {selectedDeliveryMethod && selectedDeliveryMethod.kind !== 'pickup' && (
            <fieldset className="recipient-fields">
              <legend>{t('recipient')}</legend>
              <label className="field">
                <span>{t('name')}</span>
                <input autoComplete="name" {...register('recipientName')} />
                {errors.recipientName && (
                  <small className="field-error">{errors.recipientName.message}</small>
                )}
              </label>
              <label className="field">
                <span>{t('phone')}</span>
                <input inputMode="tel" autoComplete="tel" {...register('recipientPhone')} />
                {errors.recipientPhone && (
                  <small className="field-error">{errors.recipientPhone.message}</small>
                )}
              </label>
              <label className="field">
                <span>{t('address')}</span>
                <textarea rows={3} autoComplete="street-address" {...register('address')} />
                {errors.address && <small className="field-error">{errors.address.message}</small>}
              </label>
            </fieldset>
          )}

          <fieldset>
            <legend>{t('payment')}</legend>
            <div className="payment-list">
              <label className="payment-option">
                <input type="radio" value="crypto" {...register('paymentMethod')} />
                <span><CreditCard size={19} /></span>
                <span>
                  <strong>{t('crypto')}</strong>
                  <small>{t('cryptoDescription')}</small>
                </span>
              </label>
              <label className="payment-option">
                <input type="radio" value="cash" {...register('paymentMethod')} />
                <span><LibraryBig size={19} /></span>
                <span>
                  <strong>{t('cash')}</strong>
                  <small>{t('cashDescription')}</small>
                </span>
              </label>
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
            disabled={checkoutMutation.isPending || deliveryMethodsQuery.isPending}
          >
            {checkoutMutation.isPending ? (
              <LoaderCircle className="spin" size={18} />
            ) : (
              <Check size={18} />
            )}
            {t('confirmOrder')}
          </button>
        </form>
      </section>
      </div>
      {checkoutMutation.isPending && <LoadingOverlay label={t('creatingOrder')} />}
    </>
  )
}

function OrdersView({ api }: { api: StoreApi }) {
  const queryClient = useQueryClient()
  const { formatMoney, language, orderStatus, paymentMethod, t } = useI18n()
  const formatOrderCreatedAt = (createdAt: string) =>
    new Intl.DateTimeFormat(
      { ru: 'ru-RU', uk: 'uk-UA', en: 'en-GB', de: 'de-DE' }[language],
      { dateStyle: 'medium', timeStyle: 'short' },
    ).format(new Date(createdAt))
  const ordersQuery = useQuery({
    queryKey: ['orders'],
    queryFn: () => api.listOrders(),
  })
  const paymentMutation = useMutation({
    mutationFn: (orderId: string) => api.createOrderPayment(orderId),
    onSuccess: (payment) => {
      notifySuccess()
      openExternalLink(payment.payment_url)
      void queryClient.invalidateQueries({ queryKey: ['orders'] })
    },
    onError: () => notifyError(),
  })

  if (ordersQuery.isPending) {
    return <LoadingBlock label={t('loadingOrders')} />
  }

  if (ordersQuery.isError) {
    return (
      <InlineError
        message={toUserMessage(ordersQuery.error, language)}
        onRetry={() => void ordersQuery.refetch()}
      />
    )
  }

  if (ordersQuery.data.items.length === 0) {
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
      </div>
      <div className="order-list">
        {ordersQuery.data.items.map((order) => {
          const paymentAvailable =
            order.payment_method === 'crypto' &&
            (order.status === 'awaiting_payment' || order.status === 'pending_payment')
          return (
            <article className="order-row" key={order.id}>
              <div className="order-row-header">
                <div>
                  <span className="order-id">{t('order', { id: shortId(order.id) })}</span>
                  <h2>{formatMoney(order.total_amount, order.currency)}</h2>
                  <p>{t('orderCreatedAt', { date: formatOrderCreatedAt(order.created_at) })}</p>
                </div>
                <span className={'status-pill status-' + order.status}>
                  {orderStatus(order.status)}
                </span>
              </div>
              <div className="order-details">
                <span><MapPin size={15} />{order.delivery.method_title}</span>
                <span><CreditCard size={15} />{paymentMethod(order.payment_method)}</span>
              </div>
              {order.delivery.tracking_number && (
                <p className="tracking-number">
                  {t('trackingNumber', { number: order.delivery.tracking_number })}
                </p>
              )}
              {paymentAvailable && (
                <button
                  className="button button-primary button-wide"
                  type="button"
                  disabled={paymentMutation.isPending}
                  onClick={() => paymentMutation.mutate(order.id)}
                >
                  {paymentMutation.isPending ? (
                    <LoaderCircle className="spin" size={18} />
                  ) : (
                    <CreditCard size={18} />
                  )}
                  {t('goToPayment')}
                </button>
              )}
              {paymentMutation.isError && (
                <p className="form-error">{toUserMessage(paymentMutation.error, language)}</p>
              )}
            </article>
          )
        })}
      </div>
      </section>
      {paymentMutation.isPending && <LoadingOverlay label={t('creatingPayment')} />}
    </>
  )
}

function ProductImage({
  src,
  alt,
  compact = false,
  large = false,
}: {
  src: string | null | undefined
  alt: string
  compact?: boolean
  large?: boolean
}) {
  const { t } = useI18n()
  const [failed, setFailed] = useState(false)
  const className = ['product-image', compact ? 'compact' : '', large ? 'large' : '']
    .filter(Boolean)
    .join(' ')

  if (src && !failed) {
    return <img className={className} src={src} alt={alt} onError={() => setFailed(true)} />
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
      onClick={onClick}
    >
      <span className="tab-icon">
        {icon}
        {badge ? <i>{badge}</i> : null}
      </span>
      <span>{label}</span>
    </button>
  )
}

function LoadingScreen({ label }: { label: string }) {
  return (
    <main className="status-page loading-screen">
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
      <div className="status-icon">{icon}</div>
      <h1>{title}</h1>
      <p>{description}</p>
      {actionLabel && onAction && (
        <button className="button button-primary" type="button" onClick={onAction}>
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
    <div className="loading-overlay" role="status" aria-live="polite" aria-label={label}>
      <div className="loading-overlay-panel">
        <LoadingIndicator label={label} />
      </div>
    </div>
  )
}

function LoadingIndicator({ label, compact = false }: { label: string; compact?: boolean }) {
  return (
    <div className={'loading-indicator' + (compact ? ' compact' : '')}>
      <LoaderCircle className="spin" size={compact ? 20 : 28} aria-hidden="true" />
      <span className="loading-track" aria-hidden="true"><i /></span>
      <span>{label}</span>
    </div>
  )
}

function InlineError({ message, onRetry }: { message: string; onRetry?: () => void }) {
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
    if (error.status === 503 || error.status === 0) {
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
