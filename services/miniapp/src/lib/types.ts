export type AccessStatus = 'no_access' | 'code_activated' | 'blocked'
export type AgeStatus = 'pending' | 'verified' | 'rejected'
export type DeliveryKind = 'pickup' | 'courier' | 'postal'
export type PaymentMethod = 'cash' | 'crypto'
export type PreferredLanguage = 'ru' | 'uk' | 'en' | 'de'
export type OrderStatus =
  | 'pending_review'
  | 'awaiting_payment'
  | 'pending_payment'
  | 'awaiting_cash_confirmation'
  | 'paid'
  | 'confirmed'
  | 'fulfilled'
  | 'canceled'
  | 'expired'
export type PaymentStatus =
  'creating' | 'pending' | 'succeeded' | 'failed' | 'canceled' | 'refunded'

export interface AuthResponse {
  telegram_user_id: number
  first_name: string | null
  username: string | null
  session_token: string
  expires_in_seconds: number
}

export interface CurrentUser {
  telegram_user_id: number
  access_status: AccessStatus
  age_status: AgeStatus
  age_verification_required: boolean
  preferred_language: PreferredLanguage
  order_notifications_enabled: boolean
}

export interface CatalogImage {
  image_url: string
  sort_order: number
}

export interface CatalogVariant {
  id: string
  title: string
  price_amount: number
  currency: string
  available_quantity: number
  is_active: boolean
  is_available: boolean
  images: CatalogImage[]
}

export interface CatalogProduct {
  id: string
  slug: string
  title: string
  description: string | null
  is_available: boolean
  images: CatalogImage[]
  variants: CatalogVariant[]
}

export interface CatalogProductsResponse {
  items: CatalogProduct[]
  limit: number
  offset: number
}

export interface CartItem {
  product_variant_id: string
  product_slug: string
  product_title: string
  variant_title: string
  quantity: number
  price_amount: number
  currency: string
  line_total_amount: number
  available_quantity: number
  is_available: boolean
  image_url: string | null
}

export interface Cart {
  cart_id: string | null
  items: CartItem[]
}

export interface DeliveryMethod {
  id: string
  code: string
  kind: DeliveryKind
  title: string
  description: string | null
  price_amount: number
  currency: string
}

export interface DeliveryMethodsResponse {
  items: DeliveryMethod[]
}

export interface CheckoutRequest {
  delivery_method_id: string
  payment_method: PaymentMethod
  delivery: {
    recipient_name?: string
    recipient_phone?: string
    address?: string
    pickup_point_code?: string
  }
}

export interface CheckoutResponse {
  id: string
  status: OrderStatus
  payment_method: PaymentMethod
  currency: string
  items_total_amount: number
  delivery_amount: number
  total_amount: number
  reservation_expires_at: string
  created_at: string
}

export interface CustomerOrder {
  id: string
  status: OrderStatus
  payment_method: PaymentMethod
  currency: string
  items_total_amount: number
  delivery_amount: number
  total_amount: number
  reservation_expires_at: string
  created_at: string
  delivery: {
    method_code: string
    method_kind: DeliveryKind
    method_title: string
    status: 'pending' | 'ready' | 'shipped' | 'delivered' | 'canceled'
    price_amount: number
    currency: string
    pickup_point_code: string | null
    tracking_number: string | null
  }
  payment: {
    id: string
    status: PaymentStatus
    amount: number
    currency: string
    payment_url: string | null
  } | null
}

export interface OrdersResponse {
  items: CustomerOrder[]
  limit: number
  offset: number
}

export interface CustomerOrderDetails extends CustomerOrder {
  items: Array<{
    product_variant_id: string
    product_title: string
    variant_title: string
    quantity: number
    unit_price_amount: number
    line_total_amount: number
    currency: string
  }>
}

export interface PaymentResponse {
  id: string
  status: PaymentStatus
  provider: string
  amount: number
  currency: string
  payment_url: string
}
