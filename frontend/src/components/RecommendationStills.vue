<script setup lang="ts">
import { gsap } from 'gsap'
import { ChevronLeft, ChevronRight, Pause, Play, Target } from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { DailyMovie } from '../api/daily'
import { backdropUrl } from '../catalog'
import { movieIdFromQuery, movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'
import RecommendationActions from './RecommendationActions.vue'

const props = defineProps<{ items: DailyMovie[]; showHits: boolean; loading: boolean }>()
defineEmits<{ dismiss: [number] }>()
const route = useRoute()
const viewport = ref<HTMLElement>()
const original = ref<HTMLElement>()
const cycleWidth = ref(0)
const viewportWidth = ref(0)
const onScreen = ref(false)
const pageVisible = ref(!document.hidden)
const reduced = ref(matchMedia('(prefers-reduced-motion: reduce)').matches)
const paused = ref(false)
const hovered = ref(false)
const focused = ref(false)
const broken = ref(new Set<string>())
const order = computed(() => props.items.map(item => item.movie.movie_id).join(','))
const rows = computed(() => {
  const films = props.items.map(item => ({ ...item, still: backdropUrl(item.movie.backdrop_path, 'w780') }))
  const split = Math.ceil(films.length / 2)
  return [films.slice(0, split), films.slice(split)].filter(row => row.length)
})
const scrollable = computed(() => cycleWidth.value > viewportWidth.value + 2)
const loops = computed(() => scrollable.value && !reduced.value)
const playing = computed(() => loops.value && !paused.value && !hovered.value && !focused.value
  && onScreen.value && pageVisible.value && movieIdFromQuery(route.query) === null)

let resize: ResizeObserver | undefined
let intersection: IntersectionObserver | undefined
let media: ReturnType<typeof gsap.matchMedia> | undefined
const syncVisibility = () => { pageVisible.value = !document.hidden }

function measure() {
  cycleWidth.value = original.value?.offsetWidth ?? 0
  viewportWidth.value = viewport.value?.clientWidth ?? 0
}

onMounted(() => {
  const element = viewport.value
  if (!element || !original.value) return
  resize = new ResizeObserver(measure)
  resize.observe(element)
  resize.observe(original.value)
  intersection = new IntersectionObserver(([entry]) => { onScreen.value = Boolean(entry?.isIntersecting) }, { threshold: .18 })
  intersection.observe(element)
  media = gsap.matchMedia()
  media.add({ reduced: '(prefers-reduced-motion: reduce)', standard: '(prefers-reduced-motion: no-preference)' }, context => {
    reduced.value = Boolean(context.conditions?.reduced)
  }, element)
  document.addEventListener('visibilitychange', syncVisibility)
  measure()
})

onBeforeUnmount(() => {
  resize?.disconnect()
  intersection?.disconnect()
  media?.revert()
  document.removeEventListener('visibilitychange', syncVisibility)
})

watch(order, () => { if (viewport.value) viewport.value.scrollLeft = 0 }, { flush: 'post' })
watch([playing, cycleWidth, order], ([active, width], _, cleanup) => {
  const element = viewport.value
  if (!active || !element || !width) return
  const position = { offset: 0 }
  const tween = gsap.to(position, {
    offset: width, duration: width / 42, ease: 'none', repeat: -1,
    onUpdate: () => { element.scrollLeft = position.offset % width },
  }).progress((element.scrollLeft % width) / width)
  cleanup(() => { tween.kill() })
}, { flush: 'post' })

function turn(direction: number) {
  const element = viewport.value
  if (!element || !scrollable.value) return
  paused.value = true
  const end = element.scrollWidth - element.clientWidth
  const atEnd = direction > 0 && element.scrollLeft >= end - 2
  const atStart = direction < 0 && element.scrollLeft < 2
  const left = atStart ? end : atEnd ? 0 : element.scrollLeft + direction * Math.max(165, element.clientWidth * .67)
  element.scrollTo({ left, behavior: reduced.value ? 'instant' : 'smooth' })
}

function pauseForScroll(event: WheelEvent) {
  if (Math.abs(event.deltaX) > Math.abs(event.deltaY) || event.shiftKey) paused.value = true
}

function leaveFocus(event: FocusEvent) {
  focused.value = Boolean(event.relatedTarget instanceof Node && viewport.value?.contains(event.relatedTarget))
}
</script>

<template>
  <section class="daily-stills" aria-labelledby="daily-stills-title" :aria-busy="loading">
    <header class="recommendation-results-head daily-stills__head">
      <h2 id="daily-stills-title">剧照轮播</h2>
      <div class="daily-stills__controls">
        <span>Top {{ items[0]?.rank }}–{{ items.at(-1)?.rank }}</span>
        <template v-if="scrollable">
          <button type="button" class="daily-icon-button" aria-label="向左浏览剧照" aria-controls="daily-stills-track" @click="turn(-1)"><ChevronLeft :size="18" aria-hidden="true" /></button>
          <button v-if="loops" type="button" class="daily-icon-button" :aria-label="paused ? '播放剧照轮播' : '暂停剧照轮播'"
            aria-controls="daily-stills-track" @click="paused = !paused">
            <Play v-if="paused" :size="16" aria-hidden="true" /><Pause v-else :size="16" aria-hidden="true" />
          </button>
          <button type="button" class="daily-icon-button" aria-label="向右浏览剧照" aria-controls="daily-stills-track" @click="turn(1)"><ChevronRight :size="18" aria-hidden="true" /></button>
        </template>
      </div>
    </header>
    <div id="daily-stills-track" ref="viewport" class="daily-stills__viewport" tabindex="0" role="group" aria-label="横版电影剧照"
      @pointerenter="hovered = $event.pointerType === 'mouse'" @pointerleave="hovered = false" @touchstart.passive="paused = true"
      @wheel.passive="pauseForScroll" @focusin="focused = true" @focusout="leaveFocus"
      @keydown.left.prevent="turn(-1)" @keydown.right.prevent="turn(1)">
      <div class="daily-stills__track">
        <div v-for="copy in loops ? 2 : 1" :key="copy" :ref="node => { if (copy === 1) original = node as HTMLElement | undefined }"
          class="daily-stills__group" :aria-hidden="copy === 2 ? true : undefined">
          <ol v-for="row in rows" :key="row[0]?.rank" :start="row[0]?.rank" class="daily-stills__row">
            <li v-for="item in row" :key="item.movie.movie_id" :value="item.rank" class="daily-stills__card">
              <RouterLink class="daily-stills__link" :to="movieLocation(route, item.movie.movie_id)" :tabindex="copy === 2 ? -1 : undefined"
                :aria-label="`查看${item.movie.title}`">
                <img v-if="item.still && !broken.has(item.still)" :src="item.still" alt="" width="780" height="439" loading="lazy" decoding="async"
                  @error="broken.add(item.still)" />
                <PosterImage v-else :title="item.movie.title" :src="item.movie.poster_url" :alternate="item.movie.alternate_poster_url" size="w342" />
                <span class="daily-stills__rank">#{{ item.rank }}</span>
                <span v-if="showHits && item.hit" class="recommendation-hit daily-stills__hit"><Target :size="12" aria-hidden="true" /> Hit@20</span>
                <span class="daily-stills__title">{{ item.movie.title }}</span>
              </RouterLink>
              <RecommendationActions :movie="item.movie" :duplicate="copy === 2" @dismiss="$emit('dismiss', item.movie.movie_id)" />
            </li>
          </ol>
        </div>
      </div>
    </div>
  </section>
</template>
