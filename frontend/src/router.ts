import { createRouter, createWebHistory } from 'vue-router'
import DiscoverView from './views/DiscoverView.vue'

export const labUrl = `${import.meta.env.BASE_URL}lab.html`

export const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', name: 'discover', component: DiscoverView },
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
    { path: '/:pathMatch(.*)*', redirect: { name: 'discover' } },
  ],
  scrollBehavior(to, from, saved) {
    if (saved) return saved
    if (to.hash) return { el: to.hash, top: 24 }
    if (to.path !== from.path) return { top: 0 }
  },
})
