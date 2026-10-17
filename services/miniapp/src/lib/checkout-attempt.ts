import { ApiError } from './api.ts'
import type { CheckoutRequest } from './types'

export interface CheckoutAttempt {
  key: string
  payload: CheckoutRequest
}

export function createCheckoutAttempt(
  payload: CheckoutRequest,
): CheckoutAttempt {
  const snapshot = structuredClone(payload)
  Object.freeze(snapshot.delivery)
  return Object.freeze({
    key: crypto.randomUUID(),
    payload: Object.freeze(snapshot),
  })
}

export function isCheckoutOutcomeUncertain(error: unknown): boolean {
  return (
    !(error instanceof ApiError) ||
    error.status === 0 ||
    error.status === 408 ||
    error.status >= 500
  )
}
