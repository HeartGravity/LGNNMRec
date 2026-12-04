import { createRouter, createWebHistory } from 'vue-router'
import HomeView from './views/HomeView.vue'
import { movieBackground } from './movieLocation'

export const labUrl = `${import.meta.env.BASE_URL}lab.html`

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/', name: 'home', component: HomeView,
      beforeEnter: to => {
        const catalogKeys = ['q', 'genre', 'year', 'year_min', 'year_max', 'sort', 'model_only', 'page']
        if (to.hash === '#catalog' || catalogKeys.some(key => key in to.query)) {
          return { name: 'catalog', query: to.query, replace: true }
        }
      },
    },
    { path: '/movies', name: 'catalog', component: () => import('./views/CatalogView.vue') },
    { path: '/movies/:movieId(\\d+)', name: 'movie', component: () => import('./views/MovieView.vue') },
    { path: '/account', name: 'account', component: () => import('./views/AccountView.vue') },
    { path: '/history', name: 'history', component: () => import('./views/HistoryView.vue') },
    { path: '/recommendations', name: 'recommendations', component: () => import('./views/RecommendationsView.vue') },
    {
      path: '/lab',
      component: {
        setup() {
          window.location.replace(labUrl + window.location.search + window.location.hash)
          return () => null
        },
      },
    },
    { path: '/:pathMatch(.*)*', redirect: { name: 'home' } },
  ],
  scrollBehavior(to, from, saved) {
    if ((to.query.film !== from.query.film || to.query.filmAction !== from.query.filmAction)
      && router.resolve(movieBackground(to)).fullPath === router.resolve(movieBackground(from)).fullPath) return
    if (saved) return saved
    if (to.hash) return { el: to.hash, top: 24 }
    if (to.path !== from.path || to.name === 'catalog') return { top: 0 }
  },
})
