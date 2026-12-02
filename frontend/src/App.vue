<script setup lang="ts">
import { FlaskConical, Search } from 'lucide-vue-next'
import { computed, defineAsyncComponent, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { loadModels } from './api/models'
import { restoreSession, session } from './api/session'
import IdentityMenu from './components/IdentityMenu.vue'
import MovieSearch from './components/MovieSearch.vue'
import SiteHeader from './components/SiteHeader.vue'
import { movieIdFromQuery } from './movieLocation'
import { labUrl } from './router'

const MovieDialog = defineAsyncComponent(() => import('./components/MovieDialog.vue'))
const route = useRoute()
const movieId = computed(() => movieIdFromQuery(route.query))
const home = computed(() => route.name === 'home')
const identityError = ref('')
const searchOpen = ref(false)
const searchButton = ref<HTMLButtonElement>()
const search = ref<InstanceType<typeof MovieSearch>>()
const links = [
  { name: 'home', label: '首页' },
  { name: 'recommendations', label: '每日推荐' },
  { name: 'catalog', label: '电影库' },
  { name: 'history', label: '观影档案' },
]
const current = computed(() => route.name === 'movie' ? 'catalog' : route.name)
watch(() => route.path, () => { searchOpen.value = false })

async function toggleSearch(open: boolean) {
  searchOpen.value = open
  await nextTick()
  if (open) search.value?.focus()
  else searchButton.value?.focus()
}

function closeSearchOnBlur(event: FocusEvent) {
  const next = event.relatedTarget
  if (next instanceof Element && ((event.currentTarget as Element).contains(next) || next.closest('dialog'))) return
  searchOpen.value = false
}

function focusSearch(event: KeyboardEvent) {
  if (event.target instanceof Element && event.target.closest('[role="dialog"]')) return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    if (home.value) {
      window.scrollTo({ top: 0, behavior: 'instant' })
      const field = document.getElementById('movie-search')
      if (field?.getClientRects().length) field.focus()
      else document.getElementById('home-search-trigger')?.click()
    } else {
      void toggleSearch(true)
    }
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
  <SiteHeader nav-label="主导航">
    <RouterLink v-for="link in links" :key="link.name" :to="{ name: link.name }"
      :aria-current="current === link.name ? 'page' : undefined">
      {{ link.label }}
    </RouterLink>
    <template #actions>
      <div v-if="!home" @focusout="closeSearchOnBlur" @keydown.esc="searchOpen && toggleSearch(false)">
        <button ref="searchButton" class="header-icon" type="button" aria-label="打开电影搜索" title="搜索电影"
          :aria-expanded="searchOpen" aria-controls="header-movie-search" @click="toggleSearch(!searchOpen)">
          <Search :size="19" aria-hidden="true" />
        </button>
        <div v-if="searchOpen" id="header-movie-search" class="header-search-panel">
          <MovieSearch ref="search" />
        </div>
      </div>
      <IdentityMenu v-if="!home || session.me" @error="identityError = $event" />
      <a class="header-icon lab-entry" :href="labUrl" aria-label="算法实验室" title="算法实验室">
        <FlaskConical :size="20" aria-hidden="true" />
      </a>
    </template>
  </SiteHeader>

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
