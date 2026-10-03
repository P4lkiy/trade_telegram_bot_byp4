import { useInfiniteQuery } from '@tanstack/react-query'
import type { StoreApi } from './api'
import { nextCatalogOffset } from './catalog-utils'

export function useCatalog(api: StoreApi) {
  return useInfiniteQuery({
    queryKey: ['catalog-products'],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.listProducts({ limit: 24, offset: pageParam }),
    getNextPageParam: nextCatalogOffset,
    staleTime: 60_000,
  })
}
