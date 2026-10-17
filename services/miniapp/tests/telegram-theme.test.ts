import assert from 'node:assert/strict'
import test from 'node:test'
import { syncTelegramTheme } from '../src/lib/telegram.ts'

function withWebApp(
  version: string | undefined,
  run: (calls: string[]) => void,
) {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'window')
  const calls: string[] = []
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: {
      Telegram: {
        WebApp: {
          version,
          setHeaderColor: (color: string) => calls.push(`header:${color}`),
          setBackgroundColor: (color: string) =>
            calls.push(`background:${color}`),
          setBottomBarColor: (color: string) => calls.push(`bottom:${color}`),
        },
      },
    },
  })
  try {
    run(calls)
  } finally {
    if (previous) Object.defineProperty(globalThis, 'window', previous)
    else Reflect.deleteProperty(globalThis, 'window')
  }
}

test('Telegram panels follow cover, store, and return navigation', () => {
  withWebApp('8.0', (calls) => {
    for (const cover of [true, false, true]) syncTelegramTheme(cover)
    assert.deepEqual(calls, [
      'header:#302447',
      'background:#302447',
      'bottom:#302447',
      'header:#f7f8fa',
      'background:#f7f8fa',
      'bottom:#f7f8fa',
      'header:#302447',
      'background:#302447',
      'bottom:#302447',
    ])
  })
})

test('older supported Telegram clients do not receive bottom bar commands', () => {
  withWebApp('6.1', (calls) => {
    syncTelegramTheme(false)
    assert.deepEqual(calls, ['header:#f7f8fa', 'background:#f7f8fa'])
  })
})

test('unsupported and unknown Telegram versions do not receive theme commands', () => {
  for (const version of ['6.0', undefined]) {
    withWebApp(version, (calls) => {
      syncTelegramTheme(true)
      assert.deepEqual(calls, [])
    })
  }
})

test('theme updates are optional in an ordinary browser', () => {
  const previous = Object.getOwnPropertyDescriptor(globalThis, 'window')
  Object.defineProperty(globalThis, 'window', { configurable: true, value: {} })
  try {
    assert.doesNotThrow(() => syncTelegramTheme(false))
  } finally {
    if (previous) Object.defineProperty(globalThis, 'window', previous)
    else Reflect.deleteProperty(globalThis, 'window')
  }
})
