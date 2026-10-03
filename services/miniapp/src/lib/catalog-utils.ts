import type { CatalogProduct, CatalogProductsResponse } from './types'

export type CatalogAvailability = 'all' | 'available' | 'unavailable'
export type CatalogSort = 'default' | 'price-asc' | 'price-desc' | 'name'

export function getProductImage(product: CatalogProduct): string | undefined {
  return (
    product.images[0]?.image_url ??
    product.variants.find(
      (variant) => variant.is_available && variant.images.length,
    )?.images[0]?.image_url ??
    product.variants.find((variant) => variant.images.length)?.images[0]
      ?.image_url
  )
}

export function getProductPrice(product: CatalogProduct) {
  const available = product.variants.filter((variant) => variant.is_available)
  const variants = available.length ? available : product.variants
  const first = variants[0]
  if (!first) return null
  // Do not compare minor units of different currencies as equivalent prices.
  const sameCurrency = variants.filter(
    (variant) => variant.currency === first.currency,
  )
  const amount = Math.min(
    ...sameCurrency.map((variant) => variant.price_amount),
  )
  return {
    amount,
    currency: first.currency,
    isRange: variants.some(
      (variant) =>
        variant.price_amount !== amount || variant.currency !== first.currency,
    ),
  }
}

export function nextCatalogOffset(
  page: CatalogProductsResponse,
): number | undefined {
  if (
    page.items.length === 0 ||
    page.limit < 1 ||
    page.items.length < page.limit
  )
    return undefined
  return page.offset + page.items.length
}

export function filterCatalogProducts(
  products: CatalogProduct[],
  query: string,
  availability: CatalogAvailability,
  sort: CatalogSort,
  language: string,
): CatalogProduct[] {
  const normalize = (value: string) =>
    value.normalize('NFKC').toLocaleLowerCase(language)
  const words = normalize(query).trim().split(/\s+/).filter(Boolean)
  const result = products.filter((product) => {
    if (availability === 'available' && !product.is_available) return false
    if (availability === 'unavailable' && product.is_available) return false
    const searchable = normalize(
      [
        product.title,
        product.slug,
        product.description ?? '',
        ...product.variants.map((variant) => variant.title),
      ].join(' '),
    )
    return words.every((word) => searchable.includes(word))
  })
  if (sort === 'name')
    return result.sort((a, b) => a.title.localeCompare(b.title, language))
  if (sort === 'price-asc' || sort === 'price-desc') {
    result.sort((a, b) => {
      const first = getProductPrice(a)
      const second = getProductPrice(b)
      if (!first) return second ? 1 : 0
      if (!second) return -1
      const currencyOrder = first.currency.localeCompare(second.currency)
      return (
        currencyOrder ||
        (sort === 'price-asc'
          ? first.amount - second.amount
          : second.amount - first.amount)
      )
    })
  }
  return result
}
