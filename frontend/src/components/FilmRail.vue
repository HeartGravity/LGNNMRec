<script setup lang="ts">
import { ChevronLeft, ChevronRight } from 'lucide-vue-next'
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import type { Movie } from '../api/types'
import MovieCard from './MovieCard.vue'
import RequestState from './RequestState.vue'

const props = defineProps<{
  id: string; title: string; description?: string; movies: Movie[]; ranked?: boolean;
  loading?: boolean; error?: string; empty?: string
}>()
const emit = defineEmits<{ retry: [] }>()
const rail = ref<HTMLOListElement>()
const canGoBack = ref(false)
const canGoNext = ref(false)
let observer: ResizeObserver | undefined

function measure() {
  const element = rail.value
  canGoBack.value = Boolean(element && element.scrollLeft > 2)
  canGoNext.value = Boolean(element && element.scrollLeft + element.clientWidth < element.scrollWidth - 2)
}
watch(rail, element => {
  observer?.disconnect()
  if (element) {
    observer = new ResizeObserver(measure)
    observer.observe(element)
  }
  measure()
}, { flush: 'post' })
watch(() => props.movies, async () => {
  await nextTick()
  if (rail.value) rail.value.scrollLeft = 0
  measure()
})
onBeforeUnmount(() => observer?.disconnect())

function turn(direction: number) {
  rail.value?.scrollBy({
    left: direction * (rail.value.clientWidth - 40),
    behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
  })
}
</script>

<template>
  <section :id="id" class="film-rail" :aria-labelledby="`${id}-title`">
    <header class="film-rail__header">
      <div>
        <h2 :id="`${id}-title`">{{ title }}</h2>
        <p v-if="description">{{ description }}</p>
      </div>
      <slot />
      <div v-if="canGoBack || canGoNext" class="rail-controls">
        <button type="button" :disabled="!canGoBack" :aria-label="`${title}，上一屏`" :aria-controls="`${id}-films`" @click="turn(-1)">
          <ChevronLeft :size="19" aria-hidden="true" />
        </button>
        <button type="button" :disabled="!canGoNext" :aria-label="`${title}，下一屏`" :aria-controls="`${id}-films`" @click="turn(1)">
          <ChevronRight :size="19" aria-hidden="true" />
        </button>
      </div>
    </header>
    <ol v-if="movies.length" :id="`${id}-films`" ref="rail" class="film-rail__track"
      :class="{ 'film-rail__track--ranked': ranked }" @scroll.passive="measure">
      <li v-for="(movie, index) in movies" :key="movie.movie_id" :class="{ 'film-rail__rank-item': ranked }">
        <span v-if="ranked" class="film-rail__rank" :class="{ 'film-rail__rank--double': index >= 9 }" aria-hidden="true">{{ index + 1 }}</span>
        <MovieCard :movie="movie" :eager="ranked && index < 2" curated />
      </li>
    </ol>
    <div v-else-if="loading" class="film-rail__loading" role="status" aria-label="正在加载电影">
      <div v-for="index in 7" :key="index" class="skeleton-card" aria-hidden="true"><div /><span /></div>
    </div>
    <RequestState v-else :error="error" :empty="empty || '暂无符合条件的电影。'" @retry="emit('retry')" />
  </section>
</template>
