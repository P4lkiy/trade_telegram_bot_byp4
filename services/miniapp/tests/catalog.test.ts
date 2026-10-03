import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  filterCatalogProducts,
  getProductImage,
  getProductPrice,
  nextCatalogOffset,
} from '../src/lib/catalog-utils.ts'
import type { CatalogProduct } from '../src/lib/types.ts'

function product(
  title: string,
  price: number,
  available = true,
): CatalogProduct {
  return {
    id: title,
    slug: title.toLowerCase(),
    title,
    description: null,
    is_available: available,
    images: [],
    variants: [
      {
        id: title,
        title: 'Mint',
        price_amount: price,
        currency: 'EUR',
        available_quantity: available ? 2 : 0,
        is_active: true,
        is_available: available,
        images: [],
      },
    ],
  }
}

test('search matches names and variants without case sensitivity', () => {
  const items = [product('VEYRO Studio', 2500), product('Other', 2000)]
  assert.deepEqual(
    filterCatalogProducts(items, '  studio MINT ', 'all', 'default', 'ru').map(
      (item) => item.id,
    ),
    ['VEYRO Studio'],
  )
})
test('search supports all four languages', () => {
  for (const [title, query, language] of [
    ['Коллекция', 'КОЛЛЕКЦИЯ', 'ru'],
    ['Колекція', 'КОЛЕКЦІЯ', 'uk'],
    ['Collection', 'COLLECTION', 'en'],
    ['Grün', 'GRÜN', 'de'],
  ]) {
    assert.equal(
      filterCatalogProducts(
        [product(title, 1000)],
        query,
        'all',
        'default',
        language,
      ).length,
      1,
    )
  }
})
test('availability uses the server-provided status', () => {
  const items = [product('Available', 2000), product('Sold out', 1000, false)]
  assert.equal(
    filterCatalogProducts(items, '', 'all', 'default', 'en').length,
    2,
  )
  assert.equal(
    filterCatalogProducts(items, '', 'available', 'default', 'en')[0].id,
    'Available',
  )
  assert.equal(
    filterCatalogProducts(items, '', 'unavailable', 'default', 'en')[0].id,
    'Sold out',
  )
})
test('sorting leaves source data unchanged', () => {
  const items = [product('Beta', 3000), product('Alpha', 1000)]
  assert.deepEqual(
    filterCatalogProducts(items, '', 'all', 'price-asc', 'en').map(
      (item) => item.id,
    ),
    ['Alpha', 'Beta'],
  )
  assert.deepEqual(
    filterCatalogProducts(items, '', 'all', 'price-desc', 'en').map(
      (item) => item.id,
    ),
    ['Beta', 'Alpha'],
  )
  assert.deepEqual(
    filterCatalogProducts(items, '', 'all', 'name', 'en').map(
      (item) => item.id,
    ),
    ['Alpha', 'Beta'],
  )
  assert.deepEqual(
    items.map((item) => item.id),
    ['Beta', 'Alpha'],
  )
})
test('displayed price does not advertise a cheaper unavailable variant', () => {
  const item = product('Example', 2000)
  item.variants.push({
    ...item.variants[0],
    id: 'sold-out',
    price_amount: 500,
    is_available: false,
  })
  assert.deepEqual(getProductPrice(item), {
    amount: 2000,
    currency: 'EUR',
    isRange: false,
  })
})
test('price range is based on available variants', () => {
  const item = product('Example', 2000)
  item.variants.push({ ...item.variants[0], id: 'second', price_amount: 2500 })
  assert.equal(getProductPrice(item)?.isRange, true)
})
test('mixed currencies are not compared as equivalent amounts', () => {
  const item = product('Example', 2000)
  item.variants.push({
    ...item.variants[0],
    id: 'usd',
    price_amount: 50,
    currency: 'USD',
  })
  assert.equal(getProductPrice(item)?.amount, 2000)
})
test('products without variants do not produce an infinite price', () => {
  const item = product('Empty', 1000)
  item.variants = []
  assert.equal(getProductPrice(item), null)
})
test('images prefer product gallery, then available variants, then any variant', () => {
  const item = product('Example', 2000)
  item.variants[0].images = [{ image_url: '/variant.webp', sort_order: 0 }]
  assert.equal(getProductImage(item), '/variant.webp')
  item.images = [{ image_url: '/product.webp', sort_order: 0 }]
  assert.equal(getProductImage(item), '/product.webp')
  item.images = []
  item.variants[0].is_available = false
  assert.equal(getProductImage(item), '/variant.webp')
  item.variants[0].images = []
  assert.equal(getProductImage(item), undefined)
})
test('pagination ends for short or empty pages and advances full pages', () => {
  const items = [product('One', 1000), product('Two', 2000)]
  assert.equal(nextCatalogOffset({ items, limit: 2, offset: 24 }), 26)
  assert.equal(nextCatalogOffset({ items, limit: 24, offset: 0 }), undefined)
  assert.equal(
    nextCatalogOffset({ items: [], limit: 24, offset: 48 }),
    undefined,
  )
  assert.equal(nextCatalogOffset({ items: [], limit: 0, offset: 0 }), undefined)
})
