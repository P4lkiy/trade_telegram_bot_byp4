import type { StoreApi } from './api'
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

const products: CatalogProduct[] = [
  {
    id: 'demo-product-1',
    slug: 'nova-pod',
    title: 'NOVA Pod',
    description:
      'Компактное устройство с магнитной зарядкой и сменными картриджами.',
    is_available: true,
    images: [],
    variants: [
      {
        id: 'demo-variant-1',
        title: 'Mint, 20 mg',
        price_amount: 1299,
        currency: 'EUR',
        available_quantity: 8,
        is_active: true,
        is_available: true,
        images: [],
      },
      {
        id: 'demo-variant-2',
        title: 'Berry, 20 mg',
        price_amount: 1299,
        currency: 'EUR',
        available_quantity: 0,
        is_active: true,
        is_available: false,
        images: [],
      },
    ],
  },
  {
    id: 'demo-product-2',
    slug: 'pulse-mini',
    title: 'PULSE Mini',
    description: 'Лёгкий формат для повседневного использования.',
    is_available: true,
    images: [],
    variants: [
      {
        id: 'demo-variant-3',
        title: 'Citrus, 10 mg',
        price_amount: 1099,
        currency: 'EUR',
        available_quantity: 3,
        is_active: true,
        is_available: true,
        images: [],
      },
    ],
  },
  {
    id: 'demo-product-3',
    slug: 'arc-one',
    title: 'ARC One',
    description: 'Устройство временно отсутствует на складе.',
    is_available: false,
    images: [],
    variants: [
      {
        id: 'demo-variant-4',
        title: 'Classic, 20 mg',
        price_amount: 1399,
        currency: 'EUR',
        available_quantity: 0,
        is_active: true,
        is_available: false,
        images: [],
      },
    ],
  },
]

const deliveryMethods: DeliveryMethodsResponse = {
  items: [
    {
      id: 'demo-delivery-pickup',
      code: 'berlin-center',
      kind: 'pickup',
      title: 'Самовывоз',
      description: 'Пункт выдачи в центре города.',
      price_amount: 0,
      currency: 'EUR',
    },
    {
      id: 'demo-delivery-courier',
      code: 'courier',
      kind: 'courier',
      title: 'Курьерская доставка',
      description: 'Доставим по указанному адресу.',
      price_amount: 499,
      currency: 'EUR',
    },
  ],
}

export class DemoApi implements StoreApi {
  private cart: Cart = { cart_id: null, items: [] }
  private orders: OrdersResponse = { items: [], limit: 20, offset: 0 }
  private orderDetails = new Map<string, CustomerOrderDetails>()
  private checkoutResults = new Map<string, CheckoutResponse>()
  private user: CurrentUser = {
    telegram_user_id: 1,
    access_status: 'no_access',
    age_status: 'pending',
    age_verification_required: false,
    preferred_language: 'ru',
    order_notifications_enabled: true,
  }

  setSessionToken(): void {}

  async authenticateTelegram(): Promise<AuthResponse> {
    return {
      telegram_user_id: 1,
      first_name: 'Preview',
      username: null,
      session_token: 'preview-session',
      expires_in_seconds: 900,
    }
  }

  async getCurrentUser(): Promise<CurrentUser> {
    return structuredClone(this.user)
  }

  async updatePreferredLanguage(
    language: PreferredLanguage,
  ): Promise<CurrentUser> {
    this.user.preferred_language = language
    return this.getCurrentUser()
  }

  async updateOrderNotifications(enabled: boolean): Promise<CurrentUser> {
    this.user.order_notifications_enabled = enabled
    return this.getCurrentUser()
  }

  async redeemAccessCode(): Promise<CurrentUser> {
    this.user.access_status = 'code_activated'
    this.user.age_status = 'verified'
    return this.getCurrentUser()
  }

  async listProducts(
    page = { limit: 20, offset: 0 },
  ): Promise<CatalogProductsResponse> {
    return {
      items: structuredClone(
        products.slice(page.offset, page.offset + page.limit),
      ),
      ...page,
    }
  }

  async getProduct(slug: string): Promise<CatalogProduct> {
    const product = products.find((item) => item.slug === slug)
    if (!product) {
      throw new Error('Товар не найден')
    }

    return structuredClone(product)
  }

  async getCart(): Promise<Cart> {
    return structuredClone(this.cart)
  }

  async setCartItemQuantity(
    productVariantId: string,
    quantity: number,
  ): Promise<Cart> {
    const product = products.find((item) =>
      item.variants.some((variant) => variant.id === productVariantId),
    )
    const variant = product?.variants.find(
      (item) => item.id === productVariantId,
    )
    if (
      !product ||
      !variant ||
      (quantity > 0 &&
        (!variant.is_available || quantity > variant.available_quantity))
    ) {
      throw new Error('Этот вариант сейчас недоступен в выбранном количестве')
    }

    const itemIndex = this.cart.items.findIndex(
      (item) => item.product_variant_id === productVariantId,
    )
    if (quantity === 0) {
      this.cart.items = this.cart.items.filter(
        (item) => item.product_variant_id !== productVariantId,
      )
      return this.getCart()
    }

    const nextItem = {
      product_variant_id: productVariantId,
      product_slug: product.slug,
      product_title: product.title,
      variant_title: variant.title,
      quantity,
      price_amount: variant.price_amount,
      currency: variant.currency,
      line_total_amount: variant.price_amount * quantity,
      available_quantity: variant.available_quantity,
      is_available: variant.is_available,
      image_url: null,
    }
    if (itemIndex === -1) {
      this.cart.items.push(nextItem)
    } else {
      this.cart.items[itemIndex] = nextItem
    }

    this.cart.cart_id = 'demo-cart'
    return this.getCart()
  }

  async clearCart(): Promise<void> {
    this.cart = { cart_id: null, items: [] }
  }

  async listDeliveryMethods(): Promise<DeliveryMethodsResponse> {
    return structuredClone(deliveryMethods)
  }

  async checkout(
    payload: CheckoutRequest,
    key: string,
  ): Promise<CheckoutResponse> {
    const previous = this.checkoutResults.get(key)
    if (previous) return structuredClone(previous)
    const deliveryMethod = deliveryMethods.items.find(
      (item) => item.id === payload.delivery_method_id,
    )
    if (!deliveryMethod || this.cart.items.length === 0) {
      throw new Error('Не удалось оформить заказ')
    }

    const itemsTotal = this.cart.items.reduce(
      (total, item) => total + item.line_total_amount,
      0,
    )
    const orderId = crypto.randomUUID()
    const createdAt = new Date().toISOString()
    this.orders.items.unshift({
      id: orderId,
      status: 'pending_review',
      payment_method: payload.payment_method,
      currency: 'EUR',
      items_total_amount: itemsTotal,
      delivery_amount: deliveryMethod.price_amount,
      total_amount: itemsTotal + deliveryMethod.price_amount,
      reservation_expires_at: new Date(Date.now() + 15 * 60_000).toISOString(),
      created_at: createdAt,
      delivery: {
        method_code: deliveryMethod.code,
        method_kind: deliveryMethod.kind,
        method_title: deliveryMethod.title,
        status: 'pending',
        price_amount: deliveryMethod.price_amount,
        currency: 'EUR',
        pickup_point_code:
          deliveryMethod.kind === 'pickup' ? deliveryMethod.code : null,
        tracking_number: null,
      },
      payment: null,
    })
    this.orderDetails.set(orderId, {
      ...this.orders.items[0],
      items: this.cart.items.map((item) => ({
        product_variant_id: item.product_variant_id,
        product_title: item.product_title,
        variant_title: item.variant_title,
        quantity: item.quantity,
        unit_price_amount: item.price_amount,
        line_total_amount: item.line_total_amount,
        currency: item.currency,
      })),
    })
    await this.clearCart()

    const result: CheckoutResponse = {
      id: orderId,
      status: 'pending_review',
      payment_method: payload.payment_method,
      currency: 'EUR',
      items_total_amount: itemsTotal,
      delivery_amount: deliveryMethod.price_amount,
      total_amount: itemsTotal + deliveryMethod.price_amount,
      reservation_expires_at: new Date(Date.now() + 15 * 60_000).toISOString(),
      created_at: createdAt,
    }
    this.checkoutResults.set(key, result)
    return structuredClone(result)
  }

  async listOrders(page = { limit: 20, offset: 0 }): Promise<OrdersResponse> {
    return {
      items: structuredClone(
        this.orders.items.slice(page.offset, page.offset + page.limit),
      ),
      ...page,
    }
  }

  async getOrder(id: string): Promise<CustomerOrderDetails> {
    const order = this.orderDetails.get(id)
    if (!order) throw new Error('Заказ не найден')
    return structuredClone(order)
  }

  async createOrderPayment(orderId: string): Promise<PaymentResponse> {
    return {
      id: `demo-payment-${orderId}`,
      status: 'pending',
      provider: 'demo',
      amount: 0,
      currency: 'EUR',
      payment_url: 'https://t.me/CryptoTestnetBot',
    }
  }
}
