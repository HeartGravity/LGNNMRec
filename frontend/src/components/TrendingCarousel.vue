<script setup lang="ts">
import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { ChevronLeft, ChevronRight, ImageOff, Pause, Play, RotateCw } from 'lucide-vue-next'
import { computed, nextTick, onActivated, onBeforeUnmount, onDeactivated, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { TrendingMovie } from '../api/types'
import { backdropUrl, genreLabel } from '../catalog'
import { movieIdFromQuery, movieLocation } from '../movieLocation'
import './trendingCarousel.css'

gsap.registerPlugin(ScrollTrigger)

const props = defineProps<{ movies: TrendingMovie[]; loading: boolean; error: string }>()
defineEmits<{ retry: [] }>()

const route = useRoute()
const section = ref<HTMLElement>()
const runway = ref<HTMLElement>()
const screen = ref<HTMLElement>()
const viewport = ref<HTMLElement>()
const index = ref(0)
const failed = ref(new Set<string>())
const onScreen = ref(false)
const settled = ref(true)
const keyboardFocus = ref(false)
const paused = ref(false)
const motion = matchMedia('(prefers-reduced-motion: reduce)')
const reduced = ref(motion.matches)
const pageVisible = ref(!document.hidden)
const sentenceBreaks = new Intl.Segmenter(['zh-CN', 'en-US'], { granularity: 'sentence' })
const slides = computed(() => props.movies.map(movie => ({
  movie,
  src: backdropUrl(movie.backdrop_path),
  genres: movie.genres.slice(0, 2).map(genreLabel).join(' / '),
  summary: firstSentence(movie.overview),
})))
const currentSlide = computed(() => slides.value[index.value])
const multiple = computed(() => slides.value.length > 1)
const playing = computed(() => settled.value && multiple.value && onScreen.value && pageVisible.value
  && movieIdFromQuery(route.query) === null && !keyboardFocus.value && !paused.value && !reduced.value)

function firstSentence(overview: string | null) {
  const text = overview?.trim().replace(/\s+/g, ' ')
  if (!text) return ''
  const first = sentenceBreaks.segment(text)[Symbol.iterator]().next().value?.segment.trim() ?? text
  const chinese = /\p{Script=Han}/u.test(first)
  const limit = chinese ? 90 : 160
  if (first.length <= limit) return first
  const shortened = first.slice(0, limit)
  return (chinese ? shortened : shortened.replace(/\s+\S*$/, '')) + '…'
}

function offset(position: number) {
  const total = slides.value.length
  const distance = (position - index.value + total) % total
  return distance > total / 2 ? distance - total : distance
}

function step(direction: number) {
  const total = slides.value.length
  if (settled.value && total > 1) index.value = (index.value + direction + total) % total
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
watch([playing, index], ([enabled], _, cleanup) => {
  if (!enabled) return
  const timer = window.setTimeout(() => step(1), 6500)
  cleanup(() => window.clearTimeout(timer))
})

let observer: IntersectionObserver | undefined
let motionEffects: ReturnType<typeof gsap.matchMedia> | undefined

onActivated(() => {
  const root = section.value
  const track = runway.value
  const stage = screen.value
  if (!root || !track || !stage) return

  const headerHeight = () => parseFloat(getComputedStyle(root).getPropertyValue('--header-offset'))
  const stageTop = () => `top ${headerHeight()}px`
  motionEffects = gsap.matchMedia(root)
  motionEffects.add('(prefers-reduced-motion: no-preference)', () => {
    root.classList.add('trending-carousel--scrolling')
    const updateSettled = (trigger: ScrollTrigger) => { settled.value = trigger.progress >= 1 }
    gsap.fromTo(root, { '--reveal-y': () => `${headerHeight() - innerHeight}px` }, {
      '--reveal-y': '0px',
      ease: 'none',
      scrollTrigger: { trigger: root, start: 'top bottom', end: stageTop, scrub: true, invalidateOnRefresh: true },
    })
    gsap.timeline({
      scrollTrigger: {
        trigger: root,
        start: stageTop,
        end: () => `+=${track.offsetHeight - stage.offsetHeight}`,
        scrub: true,
        invalidateOnRefresh: true,
        onUpdate: updateSettled,
        onRefresh: updateSettled,
      },
    }).fromTo(root, { '--shrink': 0 }, { '--shrink': 1, ease: 'power2.inOut', duration: .78 }, .22)
      .fromTo(root, { '--detail': 0 }, { '--detail': 1, ease: 'sine.out', duration: .16 }, .84)

    return () => {
      root.classList.remove('trending-carousel--scrolling')
      settled.value = true
    }
  })
})

onMounted(() => {
  motion.addEventListener('change', syncMotion)
  document.addEventListener('visibilitychange', syncVisibility)
  observer = new IntersectionObserver(([entry]) => { onScreen.value = entry.intersectionRatio >= .4 }, { threshold: .4 })
  if (viewport.value) observer.observe(viewport.value)
})
onDeactivated(() => {
  motionEffects?.revert()
  onScreen.value = false
  keyboardFocus.value = false
})
onBeforeUnmount(() => {
  motionEffects?.revert()
  observer?.disconnect()
  motion.removeEventListener('change', syncMotion)
  document.removeEventListener('visibilitychange', syncVisibility)
})
</script>

<template>
  <section id="trending" ref="section" class="trending-carousel" :data-ready="settled" aria-label="热门电影 Top 10" aria-roledescription="轮播">
    <div ref="runway" class="trending-carousel__runway">
      <div ref="screen" class="trending-carousel__screen">
        <div ref="viewport" class="trending-carousel__viewport">
          <div class="trending-carousel__frame" :aria-busy="loading">
            <RouterLink v-for="(slide, position) in slides" :key="slide.movie.movie_id"
              class="trending-carousel__slide" :class="{
                'trending-carousel__slide--active': position === index,
                'trending-carousel__slide--offscreen': Math.abs(offset(position)) > 1,
              }" :style="{ '--position': offset(position) }"
              :tabindex="position === index ? 0 : -1" :aria-hidden="position === index ? undefined : 'true'"
              :aria-label="`查看电影详情，${slide.movie.title}`" :to="movieLocation(route, slide.movie.movie_id)"
              @focus="keyboardFocus = ($event.target as Element).matches(':focus-visible')" @blur="keyboardFocus = false"
              @keydown.left.prevent="stepFromFilm(-1)" @keydown.right.prevent="stepFromFilm(1)">
              <template v-if="Math.abs(offset(position)) <= 2">
                <img v-if="slide.src && !failed.has(slide.src)" :src="slide.src" alt="" width="1280" height="720"
                  :loading="position === index ? 'eager' : 'lazy'" decoding="async" @error="failed.add(slide.src)" />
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
              type="button" aria-label="上一部热门电影" :disabled="!settled" @click="step(-1)"><ChevronLeft :size="25" aria-hidden="true" /></button>
            <button class="trending-carousel__icon trending-carousel__arrow trending-carousel__arrow--next"
              type="button" aria-label="下一部热门电影" :disabled="!settled" @click="step(1)"><ChevronRight :size="25" aria-hidden="true" /></button>
          </template>
        </div>

        <p v-if="currentSlide" class="trending-carousel__caption" :aria-hidden="!settled">
          <strong v-if="currentSlide.genres">{{ currentSlide.genres }}</strong>
          <span v-if="currentSlide.genres && currentSlide.summary" aria-hidden="true"> · </span>{{ currentSlide.summary }}
        </p>
        <div v-if="multiple" class="trending-carousel__controls" :inert="!settled">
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
      </div>
    </div>
  </section>
</template>
