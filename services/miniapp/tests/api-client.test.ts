import assert from 'node:assert/strict'
import test from 'node:test'
import { ApiClient, ApiError } from '../src/lib/api.ts'
import { DemoApi } from '../src/lib/demo-api.ts'
import {
  createCheckoutAttempt,
  isCheckoutOutcomeUncertain,
} from '../src/lib/checkout-attempt.ts'
import type { CheckoutRequest } from '../src/lib/types.ts'

const payload: CheckoutRequest = {
  delivery_method_id: 'courier',
  payment_method: 'cash',
  delivery: {
    recipient_name: 'Test',
    recipient_phone: '+49123456789',
    address: 'Test street',
  },
}
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })

test('preview checkout replays one result and retains the original order items', async () => {
  const api = new DemoApi()
  await api.setCartItemQuantity('demo-variant-1', 1)
  const request = { ...payload, delivery_method_id: 'demo-delivery-courier' }
  const attempt = createCheckoutAttempt(request)
  const first = await api.checkout(attempt.payload, attempt.key)
  await api.setCartItemQuantity('demo-variant-1', 2)
  const repeated = await api.checkout(attempt.payload, attempt.key)
  assert.equal(first.id, repeated.id)
  assert.equal((await api.listOrders()).items.length, 1)
  assert.equal((await api.getOrder(first.id)).items[0].quantity, 1)
  assert.equal((await api.getCart()).items[0].quantity, 2)
})

test('checkout keeps the same key and payload after losing the response', async (t) => {
  const requests: RequestInit[] = []
  t.mock.method(globalThis, 'fetch', async (_url, init: RequestInit) => {
    requests.push(init)
    if (requests.length === 1) throw new TypeError('Lost response')
    return json({ id: 'same-order' })
  })
  const api = new ApiClient('http://api.test')
  const attempt = createCheckoutAttempt(payload)
  await assert.rejects(
    api.checkout(attempt.payload, attempt.key),
    (error: unknown) => error instanceof ApiError && error.status === 0,
  )
  assert.equal(
    (await api.checkout(attempt.payload, attempt.key)).id,
    'same-order',
  )
  assert.equal(
    new Headers(requests[0].headers).get('Idempotency-Key'),
    new Headers(requests[1].headers).get('Idempotency-Key'),
  )
  assert.equal(requests[0].body, requests[1].body)
})

test('parallel 401 responses share one session recovery', async (t) => {
  let recoveries = 0
  const keys: string[] = []
  const api = new ApiClient('http://api.test')
  api.setSessionToken('expired')
  api.setSessionRecovery(async () => {
    recoveries++
    await new Promise((resolve) => setTimeout(resolve, 10))
    return 'fresh'
  })
  t.mock.method(globalThis, 'fetch', async (url: string, init: RequestInit) => {
    const headers = new Headers(init.headers)
    if (url.endsWith('/orders/checkout'))
      keys.push(headers.get('Idempotency-Key')!)
    return headers.get('Authorization') === 'Bearer expired'
      ? json({}, 401)
      : json({ id: 'order', cart_id: null, items: [] })
  })
  await Promise.all([api.getCart(), api.checkout(payload, 'stable-key')])
  assert.equal(recoveries, 1)
  assert.deepEqual(keys, ['stable-key', 'stable-key'])
})

test('expired Telegram data stops recovery rather than creating a loop', async (t) => {
  let recoveries = 0
  const api = new ApiClient('http://api.test')
  api.setSessionToken('expired')
  api.setSessionRecovery(async () => {
    recoveries++
    throw new ApiError(401, 'Expired initData')
  })
  t.mock.method(globalThis, 'fetch', async () => json({}, 401))
  await assert.rejects(api.getCart(), ApiError)
  await assert.rejects(api.getCart(), ApiError)
  assert.equal(recoveries, 1)
})

test('request replay only happens once if the renewed token is rejected', async (t) => {
  let requests = 0
  let recoveries = 0
  const api = new ApiClient('http://api.test')
  api.setSessionToken('expired')
  api.setSessionRecovery(async () => {
    recoveries++
    return 'still-invalid'
  })
  t.mock.method(globalThis, 'fetch', async () => {
    requests++
    return json({}, 401)
  })
  await assert.rejects(api.getCart(), ApiError)
  assert.equal(requests, 2)
  await assert.rejects(api.getCart(), ApiError)
  assert.equal(recoveries, 1)
})

test('checkout snapshots are independent and do not contain mutable input references', () => {
  const input = structuredClone(payload)
  const a = createCheckoutAttempt(input)
  assert.ok(
    Object.isFrozen(a) &&
      Object.isFrozen(a.payload) &&
      Object.isFrozen(a.payload.delivery),
  )
  input.delivery.address = 'Changed'
  assert.equal(a.payload.delivery.address, 'Test street')
  assert.notEqual(a.key, createCheckoutAttempt(payload).key)
  assert.equal(
    isCheckoutOutcomeUncertain(new ApiError(409, 'Unavailable')),
    false,
  )
  for (const status of [0, 408, 500, 503])
    assert.equal(
      isCheckoutOutcomeUncertain(new ApiError(status, 'Unknown outcome')),
      true,
    )
})

test('order details use the existing customer endpoint and encode the ID', async (t) => {
  let path = ''
  t.mock.method(globalThis, 'fetch', async (url: string) => {
    path = url
    return json({ items: [] })
  })
  await new ApiClient('http://api.test').getOrder('id/with/slash')
  assert.equal(path, 'http://api.test/orders/id%2Fwith%2Fslash')
})

test('a malformed successful response does not discard an uncertain checkout', async (t) => {
  t.mock.method(
    globalThis,
    'fetch',
    async () => new Response('broken-json', { status: 200 }),
  )
  const api = new ApiClient('http://api.test')
  await assert.rejects(
    api.checkout(payload, 'key'),
    (error: unknown) =>
      error instanceof ApiError &&
      error.status === 502 &&
      isCheckoutOutcomeUncertain(error),
  )
})
