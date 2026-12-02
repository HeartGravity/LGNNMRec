<script setup lang="ts">
import { ChevronLeft, ChevronRight, ImageOff, Pause, Play, RotateCw } from 'lucide-vue-next'
import { computed, nextTick, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { Movie } from '../api/types'
import { backdropUrl } from '../catalog'
import { movieLocation } from '../movieLocation'
import './trendingCarousel.css'

const props = defineProps<{ movies: Movie[]; loading: boolean; error: string }>()
defineEmits<{ retry: [] }>()

const route = useRoute()
const viewport = ref<HTMLElement>()
const index = ref(0)
const failed = ref(new Set<string>())
const onScreen = ref(false)
const hovered = ref(false)
const focused = ref(false)
const paused = ref(false)
const motion = matchMedia('(prefers-reduced-motion: reduce)')
const reduced = ref(motion.matches)
const pageVisible = ref(!document.hidden)
const slides = computed(() => props.movies.map(movie => ({ movie, src: backdropUrl(movie.backdrop_path) })))
const multiple = computed(() => slides.value.length > 1)
const playing = computed(() => multiple.value && onScreen.value && pageVisible.value
  && !hovered.value && !focused.value && !paused.value && !reduced.value)

function offset(position: number) {
  const total = slides.value.length
  const distance = (position - index.value + total) % total
  return distance > total / 2 ? distance - total : distance
}

function step(direction: number) {
  const total = slides.value.length
  if (total > 1) index.value = (index.value + direction + total) % total
}

async function stepFromFilm(direction: number) {
  step(direction)
  await nextTick()
  viewport.value?.querySelector<HTMLAnchorElement>('.trending-carousel__slide--active')?.focus({ preventScroll: true })
}

function syncMotion() { reduced.value = motion.matches }
function syncVisibility() { pageVisible.value = !document.hidden }

watch(() => props.movies, () => {
  index.value = 0
  failed.value.clear()
})
watch(playing, (enabled, _, cleanup) => {
  if (!enabled) return
  const timer = window.setInterval(() => step(1), 7200)
  cleanup(() => window.clearInterval(timer))
})

let observer: IntersectionObserver | undefined
onMounted(() => {
  motion.addEventListener('change', syncMotion)
  document.addEventListener('visibilitychange', syncVisibility)
  observer = new IntersectionObserver(([entry]) => { onScreen.value = entry.intersectionRatio >= .4 }, { threshold: .4 })
  if (viewport.value) observer.observe(viewport.value)
})
onDeactivated(() => {
  onScreen.value = false
  hovered.value = false
  focused.value = false
})
onBeforeUnmount(() => {
  observer?.disconnect()
  motion.removeEventListener('change', syncMotion)
  document.removeEventListener('visibilitychange', syncVisibility)
})
</script>

<template>
  <section id="trending" class="trending-carousel" aria-label="热门电影 Top 10" aria-roledescription="轮播">
    <div ref="viewport" class="trending-carousel__viewport" @mouseenter="hovered = true" @mouseleave="hovered = false">
      <div class="trending-carousel__frame" :aria-busy="loading">
        <RouterLink v-for="(slide, position) in slides" :key="slide.movie.movie_id"
          class="trending-carousel__slide" :class="{
            'trending-carousel__slide--active': position === index,
            'trending-carousel__slide--offscreen': Math.abs(offset(position)) > 1,
          }" :style="{ '--position': offset(position) }"
          :tabindex="position === index ? 0 : -1" :aria-hidden="position === index ? undefined : 'true'"
          :aria-label="`查看电影详情，${slide.movie.title}`" :to="movieLocation(route, slide.movie.movie_id)"
          @focus="focused = true" @blur="focused = false"
          @keydown.left.prevent="stepFromFilm(-1)" @keydown.right.prevent="stepFromFilm(1)">
          <template v-if="Math.abs(offset(position)) <= 2">
            <img v-if="slide.src && !failed.has(slide.src)" :src="slide.src" alt="" width="1280" height="720"
              loading="lazy" decoding="async" @error="failed.add(slide.src)" />
            <ImageOff v-else :size="30" aria-hidden="true" />
          </template>
        </RouterLink>
        <div v-if="!slides.length" class="trending-carousel__blank" :class="{ 'trending-carousel__blank--loading': loading }">
          <span class="sr-only" role="status">{{ loading ? '正在加载热门电影' : error || '暂无热门电影' }}</span>
          <button v-if="error" class="trending-carousel__icon" type="button" aria-label="重新加载热门电影" @click="$emit('retry')">
            <RotateCw :size="20" aria-hidden="true" />
          </button>
        </div>
      </div>

      <template v-if="multiple">
        <button class="trending-carousel__icon trending-carousel__arrow trending-carousel__arrow--prev"
          type="button" aria-label="上一部热门电影" @click="step(-1)"><ChevronLeft :size="25" aria-hidden="true" /></button>
        <button class="trending-carousel__icon trending-carousel__arrow trending-carousel__arrow--next"
          type="button" aria-label="下一部热门电影" @click="step(1)"><ChevronRight :size="25" aria-hidden="true" /></button>
      </template>
    </div>

    <div v-if="multiple" class="trending-carousel__controls">
      <div class="trending-carousel__dots" role="group" aria-label="选择热门电影">
        <button v-for="(slide, position) in slides" :key="slide.movie.movie_id" type="button"
          :aria-label="`第 ${position + 1} 部，${slide.movie.title}`" :aria-current="position === index ? 'true' : undefined"
          @click="index = position"></button>
      </div>
      <button v-if="!reduced" class="trending-carousel__icon trending-carousel__playback" type="button"
        :aria-label="paused ? '播放热门电影轮播' : '暂停热门电影轮播'" @click="paused = !paused">
        <Play v-if="paused" :size="15" aria-hidden="true" /><Pause v-else :size="15" aria-hidden="true" />
      </button>
    </div>
  </section>
</template>
