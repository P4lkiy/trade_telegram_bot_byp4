import type {
  AuthResponse,
  Cart,
  CatalogProduct,
  CatalogProductsResponse,
  CheckoutRequest,
  CheckoutResponse,
  CurrentUser,
  CustomerOrderDetails,
  DeliveryMethodsResponse,
  OrdersResponse,
  PaymentResponse,
  PreferredLanguage,
} from './types'

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export interface StoreApi {
  setSessionToken(sessionToken: string | null): void
  authenticateTelegram(initData: string): Promise<AuthResponse>
  getCurrentUser(): Promise<CurrentUser>
  updatePreferredLanguage(language: PreferredLanguage): Promise<CurrentUser>
  updateOrderNotifications(enabled: boolean): Promise<CurrentUser>
  redeemAccessCode(accessCode: string): Promise<CurrentUser>
  listProducts(page?: {
    limit: number
    offset: number
  }): Promise<CatalogProductsResponse>
  getProduct(slug: string): Promise<CatalogProduct>
  getCart(): Promise<Cart>
  setCartItemQuantity(productVariantId: string, quantity: number): Promise<Cart>
  clearCart(): Promise<void>
  listDeliveryMethods(): Promise<DeliveryMethodsResponse>
  checkout(
    payload: CheckoutRequest,
    idempotencyKey: string,
  ): Promise<CheckoutResponse>
  listOrders(page?: { limit: number; offset: number }): Promise<OrdersResponse>
  getOrder(orderId: string): Promise<CustomerOrderDetails>
  createOrderPayment(orderId: string): Promise<PaymentResponse>
}

export class ApiClient implements StoreApi {
  private readonly baseUrl: string
  private sessionToken: string | null = null
  private recoverSession: (() => Promise<string>) | null = null
  private recovery: Promise<void> | null = null
  private rejectedToken: string | null = null

  constructor(
    baseUrl = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000',
  ) {
    this.baseUrl = baseUrl.replace(/\/$/, '')
  }

  setSessionToken(sessionToken: string | null): void {
    this.sessionToken = sessionToken
    this.rejectedToken = null
  }

  setSessionRecovery(recover: () => Promise<string>): void {
    this.recoverSession = recover
  }

  authenticateTelegram(initData: string): Promise<AuthResponse> {
    return this.request('/auth/telegram-miniapp', {
      method: 'POST',
      body: JSON.stringify({ init_data: initData }),
    })
  }

  getCurrentUser(): Promise<CurrentUser> {
    return this.request('/me')
  }

  updatePreferredLanguage(language: PreferredLanguage): Promise<CurrentUser> {
    return this.request('/me/preferred-language', {
      method: 'PATCH',
      body: JSON.stringify({ preferred_language: language }),
    })
  }

  updateOrderNotifications(enabled: boolean): Promise<CurrentUser> {
    return this.request('/me/notification-preferences', {
      method: 'PATCH',
      body: JSON.stringify({ order_notifications_enabled: enabled }),
    })
  }

  redeemAccessCode(accessCode: string): Promise<CurrentUser> {
    return this.request('/access-codes/redeem', {
      method: 'POST',
      body: JSON.stringify({ access_code: accessCode }),
    })
  }

  listProducts(page?: {
    limit: number
    offset: number
  }): Promise<CatalogProductsResponse> {
    const params = page
      ? `?${new URLSearchParams({ limit: String(page.limit), offset: String(page.offset) })}`
      : ''
    return this.request(`/catalog/products${params}`)
  }

  getProduct(slug: string): Promise<CatalogProduct> {
    return this.request(`/catalog/products/${encodeURIComponent(slug)}`)
  }

  getCart(): Promise<Cart> {
    return this.request('/cart')
  }

  setCartItemQuantity(
    productVariantId: string,
    quantity: number,
  ): Promise<Cart> {
    return this.request(`/cart/items/${encodeURIComponent(productVariantId)}`, {
      method: 'PUT',
      body: JSON.stringify({ quantity }),
    })
  }

  clearCart(): Promise<void> {
    return this.request('/cart', { method: 'DELETE' })
  }

  listDeliveryMethods(): Promise<DeliveryMethodsResponse> {
    return this.request('/delivery-methods')
  }

  checkout(
    payload: CheckoutRequest,
    idempotencyKey: string,
  ): Promise<CheckoutResponse> {
    return this.request('/orders/checkout', {
      method: 'POST',
      headers: { 'Idempotency-Key': idempotencyKey },
      body: JSON.stringify(payload),
    })
  }

  listOrders(page = { limit: 20, offset: 0 }): Promise<OrdersResponse> {
    return this.request(
      `/orders?${new URLSearchParams({ limit: String(page.limit), offset: String(page.offset) })}`,
    )
  }

  getOrder(orderId: string): Promise<CustomerOrderDetails> {
    return this.request(`/orders/${encodeURIComponent(orderId)}`)
  }

  createOrderPayment(orderId: string): Promise<PaymentResponse> {
    return this.request(`/orders/${encodeURIComponent(orderId)}/payment`, {
      method: 'POST',
      headers: { 'Idempotency-Key': crypto.randomUUID() },
    })
  }

  private async request<T>(
    path: string,
    init: RequestInit = {},
    allowRecovery = true,
  ): Promise<T> {
    const token = this.sessionToken
    const headers = new Headers(init.headers)
    headers.set('Accept', 'application/json')

    if (init.body !== undefined) {
      headers.set('Content-Type', 'application/json')
    }

    if (token !== null && path !== '/auth/telegram-miniapp') {
      headers.set('Authorization', `Bearer ${token}`)
    }

    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 20_000)
    try {
      let response: Response
      try {
        response = await fetch(`${this.baseUrl}${path}`, {
          ...init,
          headers,
          signal: controller.signal,
        })
      } catch {
        throw new ApiError(0, 'Не удалось подключиться к магазину')
      }
      if (
        response.status === 401 &&
        allowRecovery &&
        token &&
        this.recoverSession &&
        path !== '/auth/telegram-miniapp'
      ) {
        if (this.rejectedToken === token)
          throw new ApiError(401, 'Сессия истекла')
        if (this.sessionToken === token) {
          if (!this.recovery) {
            this.recovery = this.recoverSession()
              .then((next) => this.setSessionToken(next))
              .catch((error) => {
                if (error instanceof ApiError && error.status === 401)
                  this.rejectedToken = token
                throw error
              })
              .finally(() => {
                this.recovery = null
              })
          }
          await this.recovery
        }
        return this.request<T>(path, init, false)
      }
      if (response.status === 204) return undefined as T
      if (response.status === 401 && !allowRecovery) this.rejectedToken = token
      const payload: unknown = await response.json().catch(() => null)
      if (!response.ok)
        throw new ApiError(
          response.status,
          getErrorDetail(payload) ?? 'Запрос не выполнен',
        )
      if (payload === null)
        throw new ApiError(502, 'Некорректный ответ сервера')
      return payload as T
    } finally {
      clearTimeout(timeout)
    }
  }
}

function getErrorDetail(payload: unknown): string | null {
  if (
    typeof payload === 'object' &&
    payload !== null &&
    'detail' in payload &&
    typeof payload.detail === 'string'
  ) {
    return payload.detail
  }

  return null
}
