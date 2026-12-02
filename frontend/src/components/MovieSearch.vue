<script setup lang="ts">
import { ArrowLeft, Search } from 'lucide-vue-next'
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/client'
import type { Movie, Page } from '../api/types'
import { secondaryMovieTitle } from '../catalog'
import { movieLocation } from '../movieLocation'
import './movieSearch.css'

defineProps<{ prominent?: boolean }>()
defineEmits<{ back: [] }>()
const route = useRoute()
const router = useRouter()
const listId = useId()
const field = ref<HTMLFormElement>()
const input = ref<HTMLInputElement>()
const term = ref('')
const matches = ref<Movie[]>([])
const activeIndex = ref(-1)
const focused = ref(false)
const dismissed = ref(false)
const loading = ref(false)
const open = computed(() => focused.value && !dismissed.value && term.value.trim().length > 0 && (loading.value || matches.value.length > 0))
const optionId = (index: number) => `${listId}-${index}`
defineExpose({ focus: () => input.value?.focus({ preventScroll: true }) })

watch(() => route.query.q, q => {
  term.value = typeof q === 'string' ? q : ''
}, { immediate: true })

watch(() => [term.value.trim(), focused.value, dismissed.value] as const, ([q, focus, hide], _, cleanup) => {
  matches.value = []
  activeIndex.value = -1
  loading.value = false
  if (!q || !focus || hide) return
  const controller = new AbortController()
  loading.value = true
  const timer = window.setTimeout(async () => {
    try {
      const page = await api<Page<Movie>>('/movies', { signal: controller.signal, params: { q, sort: 'relevance', page_size: 6 } })
      if (!controller.signal.aborted) matches.value = page.items
    } catch {
      if (!controller.signal.aborted) matches.value = []
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }, 220)
  cleanup(() => { window.clearTimeout(timer); controller.abort() })
})

function closeWhenLeaving(event: FocusEvent) {
  if (!(event.relatedTarget instanceof Node) || !field.value?.contains(event.relatedTarget)) focused.value = false
}
function select(movie: Movie) {
  dismissed.value = true
  void router.push(movieLocation(route, movie.movie_id))
}
function submit() {
  const selected = open.value ? matches.value[activeIndex.value] : undefined
  if (selected) return select(selected)
  dismissed.value = true
  const q = term.value.trim()
  void router.push({ name: 'catalog', query: q ? { q } : {} })
}
async function navigate(event: KeyboardEvent) {
  if (event.isComposing) return
  if (event.key === 'Escape' && open.value) {
    dismissed.value = true
    event.stopPropagation()
    event.preventDefault()
  }
  if (!open.value || !matches.value.length || !['ArrowDown', 'ArrowUp'].includes(event.key)) return
  event.preventDefault()
  const count = matches.value.length
  activeIndex.value = event.key === 'ArrowDown' ? (activeIndex.value + 1) % count : (activeIndex.value <= 0 ? count - 1 : activeIndex.value - 1)
  await nextTick()
  document.getElementById(optionId(activeIndex.value))?.scrollIntoView({ block: 'nearest' })
}
</script>

<template>
  <form ref="field" class="glass-search movie-search" :class="prominent ? 'hero-search' : 'header-search'"
    role="search" aria-label="搜索电影" @submit.prevent="submit" @focusout="closeWhenLeaving">
    <button v-if="prominent" class="hero-search__back" type="button" aria-label="收起搜索" @click="$emit('back')">
      <ArrowLeft :size="19" aria-hidden="true" />
    </button>
    <Search v-else aria-hidden="true" :size="17" />
    <input id="movie-search" ref="input" v-model="term" type="search" role="combobox" aria-autocomplete="list" maxlength="120"
      aria-label="搜索片名" aria-keyshortcuts="Control+k Meta+k" autocomplete="off"
      :aria-expanded="open" :aria-controls="open ? listId : undefined"
      :aria-activedescendant="open && activeIndex >= 0 ? optionId(activeIndex) : undefined"
      :placeholder="prominent ? '输入中文或英文片名…' : '搜索电影…'"
      @focus="focused = true" @click="dismissed = false" @input="dismissed = false" @keydown="navigate" />
    <button v-if="prominent" class="hero-search__submit" type="submit" aria-label="提交搜索"><Search :size="20" aria-hidden="true" /></button>
    <button v-else type="submit" aria-label="提交搜索"><span aria-hidden="true">搜索</span></button>
    <div v-if="open" class="movie-search__results">
      <p v-if="loading" role="status">正在搜索…</p>
      <ul :id="listId" role="listbox" aria-label="片名联想">
        <li v-for="(movie, index) in matches" :id="optionId(index)" :key="movie.movie_id" role="option"
          :aria-selected="activeIndex === index" @pointerdown.prevent @click="select(movie)">
          <span><strong>{{ movie.title }}</strong><small v-if="secondaryMovieTitle(movie)">{{ secondaryMovieTitle(movie) }}</small></span>
          <small v-if="movie.release_year">{{ movie.release_year }}</small>
        </li>
      </ul>
    </div>
  </form>
</template>
