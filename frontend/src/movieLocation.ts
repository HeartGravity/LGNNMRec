import type { LocationQuery, RouteLocationNormalizedLoaded } from 'vue-router'

export type FilmAction = 'rate' | 'feedback'

export function movieIdFromQuery(query: LocationQuery) {
  const value = query.film
  if (typeof value !== 'string' || !/^[1-9]\d{0,9}$/.test(value)) return null
  const id = Number(value)
  return id <= 2_147_483_647 ? id : null
}

export function movieLocation(route: RouteLocationNormalizedLoaded, id: number, action?: FilmAction) {
  if (route.name === 'movie' && !action) return { name: 'movie', params: { movieId: id } }
  return {
    path: route.path, hash: route.hash, query: { ...route.query, film: id, filmAction: action },
    replace: movieIdFromQuery(route.query) !== null,
  }
}

export function movieBackground(route: RouteLocationNormalizedLoaded) {
  const query = { ...route.query }
  delete query.film
  delete query.filmAction
  return { path: route.path, hash: route.hash, query }
}
