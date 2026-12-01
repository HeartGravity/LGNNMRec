<script setup lang="ts">
import { FlaskConical } from 'lucide-vue-next'
import { computed, defineAsyncComponent, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { loadModels } from './api/models'
import { restoreSession } from './api/session'
import BrandMark from './components/BrandMark.vue'
import IdentityMenu from './components/IdentityMenu.vue'
import MovieSearch from './components/MovieSearch.vue'
import { movieIdFromQuery } from './movieLocation'
import { labUrl } from './router'
import './navbar.css'

const MovieDialog = defineAsyncComponent(() => import('./components/MovieDialog.vue'))
const route = useRoute()
const movieId = computed(() => movieIdFromQuery(route.query))
const home = computed(() => route.name === 'home')
const identityError = ref('')
const links = [
  { name: 'home', label: '首页' },
  { name: 'catalog', label: '电影库' },
  { name: 'recommendations', label: '为你推荐' },
  { name: 'history', label: '观影档案' },
]
const current = computed(() => route.name === 'movie' ? 'catalog' : route.name)

function focusSearch(event: KeyboardEvent) {
  if (event.target instanceof Element && event.target.closest('[role="dialog"]')) return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    const input = document.getElementById('movie-search')
    if (!input) return
    event.preventDefault()
    input.focus()
  }
}

onMounted(() => {
  void restoreSession()
  void loadModels()
  window.addEventListener('keydown', focusSearch)
})
onBeforeUnmount(() => window.removeEventListener('keydown', focusSearch))
</script>

<template>
  <header class="site-header glass-header">
    <div class="app-frame header-inner">
      <RouterLink class="wordmark" :to="{ name: 'home' }" aria-label="LGNNMRec 首页">
        <BrandMark />
        <span>LGNN<span class="wordmark-accent">MRec</span></span>
      </RouterLink>

      <nav class="site-nav" aria-label="主导航">
        <RouterLink v-for="link in links" :key="link.name" :to="{ name: link.name }"
          :aria-current="current === link.name ? 'page' : undefined" :class="{ 'nav-active': current === link.name }">
          {{ link.label }}
        </RouterLink>
      </nav>

      <div class="header-actions">
        <MovieSearch v-if="!home" />
        <div class="header-end">
          <IdentityMenu @error="identityError = $event" />
          <a class="lab-entry" :href="labUrl" aria-label="算法实验室">
            <FlaskConical :size="16" aria-hidden="true" /><span>算法实验室</span>
          </a>
        </div>
      </div>
    </div>
  </header>

  <main class="main-frame" :class="{ 'app-frame': !home }">
    <p v-if="identityError" class="inline-error global-error" :class="{ 'app-frame': home }" role="alert">{{ identityError }}</p>
    <RouterView v-slot="{ Component }">
      <KeepAlive include="HomeView"><component :is="Component" /></KeepAlive>
    </RouterView>
  </main>
  <MovieDialog v-if="movieId !== null" :movie-id="movieId" />
  <footer class="app-frame site-footer">
    <span>LGNNMRec</span>
    <span>电影数据来自 MovieLens 与 TMDB 等来源</span>
  </footer>
</template>
