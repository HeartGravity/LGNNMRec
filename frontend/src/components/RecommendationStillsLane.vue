<script setup lang="ts">
import { gsap } from 'gsap'
import { Target } from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { DailyMovie } from '../api/daily'
import { backdropUrl } from '../catalog'
import { movieIdFromQuery, movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'
import RecommendationActions from './RecommendationActions.vue'

const props = defineProps<{ id: string; items: DailyMovie[]; showHits: boolean; reduced: boolean; paused: boolean; staggered: boolean }>()
defineEmits<{ dismiss: [number] }>()
const route = useRoute()
const viewport = ref<HTMLElement>()
const original = ref<HTMLOListElement>()
const cycleWidth = ref(0)
const scrollable = ref(false)
const onScreen = ref(false)
const pageVisible = ref(!document.hidden)
const hovered = ref(false)
const keyboardFocused = ref(false)
const browsing = ref(false)
const broken = ref(new Set<string>())
const films = computed(() => props.items.map(item => ({ ...item, still: backdropUrl(item.movie.backdrop_path, 'w780') })))
const order = computed(() => films.value.map(item => item.movie.movie_id).join(','))
const loops = computed(() => scrollable.value && !props.reduced)
const playing = computed(() => loops.value && !props.paused && !keyboardFocused.value && !browsing.value
  && onScreen.value && pageVisible.value && movieIdFromQuery(route.query) === null)

const normalSpeed = 66
const hoverScale = .36
let tween: gsap.core.Tween | undefined
let speedTween: gsap.core.Tween | undefined
let resize: ResizeObserver | undefined
let intersection: IntersectionObserver | undefined
let manualTimer: number | undefined

function syncVisibility() { pageVisible.value = !document.hidden }
function measure() {
  const element = viewport.value
  const row = original.value
  if (!element || !row) return
  const width = row.getBoundingClientRect().width
  const tailGap = parseFloat(getComputedStyle(row).paddingInlineEnd)
  cycleWidth.value = width
  scrollable.value = width - tailGap > element.clientWidth + 1
}
onMounted(() => {
  const element = viewport.value
  if (!element || !original.value) return
  resize = new ResizeObserver(measure)
  resize.observe(element)
  resize.observe(original.value)
  intersection = new IntersectionObserver(([entry]) => { onScreen.value = Boolean(entry?.isIntersecting) }, { threshold: .1 })
  intersection.observe(element)
  document.addEventListener('visibilitychange', syncVisibility)
  measure()
})
onBeforeUnmount(() => {
  resize?.disconnect()
  intersection?.disconnect()
  document.removeEventListener('visibilitychange', syncVisibility)
  window.clearTimeout(manualTimer)
  speedTween?.kill()
})

watch([order, loops], () => {
  const element = viewport.value
  if (!element) return
  element.scrollLeft = props.staggered && loops.value ? cycleWidth.value / props.items.length * .42 : 0
}, { flush: 'post' })

watch([playing, cycleWidth, order], ([active, width], _, cleanup) => {
  const element = viewport.value
  if (!active || !element || !width) return
  const position = { offset: 0 }
  const playback = gsap.to(position, {
    offset: width, duration: width / normalSpeed, ease: 'none', repeat: -1, paused: true,
    onUpdate: () => { element.scrollLeft = position.offset % width },
  })
  tween = playback
  playback.progress((element.scrollLeft % width) / width).timeScale(hovered.value ? hoverScale : 1).play()
  cleanup(() => {
    speedTween?.kill()
    playback.kill()
    tween = undefined
  })
}, { flush: 'post' })

watch(hovered, slow => {
  if (tween) speedTween = gsap.to(tween, { timeScale: slow ? hoverScale : 1, duration: .32, ease: 'power2.out', overwrite: true })
})

function pauseForManualBrowse() {
  browsing.value = true
  window.clearTimeout(manualTimer)
  manualTimer = window.setTimeout(() => { browsing.value = false }, 1800)
}
function pauseForWheel(event: WheelEvent) {
  if (Math.abs(event.deltaX) > Math.abs(event.deltaY) || event.shiftKey) pauseForManualBrowse()
}
function focusIn(event: FocusEvent) {
  keyboardFocused.value = event.target instanceof Element && event.target.matches(':focus-visible')
}
function focusOut(event: FocusEvent) {
  if (!(event.relatedTarget instanceof Node) || !viewport.value?.contains(event.relatedTarget)) keyboardFocused.value = false
}
function turn(direction: number) {
  const element = viewport.value
  if (!element || !scrollable.value) return
  pauseForManualBrowse()
  const end = element.scrollWidth - element.clientWidth
  const left = direction < 0 && element.scrollLeft < 2 ? end : direction > 0 && element.scrollLeft >= end - 2 ? 0
    : element.scrollLeft + direction * cycleWidth.value / props.items.length
  element.scrollTo({ left, behavior: props.reduced ? 'instant' : 'smooth' })
}
</script>

<template>
  <div :id="id" ref="viewport" class="daily-stills__viewport" role="group" :tabindex="scrollable ? 0 : undefined"
    :aria-label="`第 ${items[0]?.rank} 至 ${items.at(-1)?.rank} 名剧照`"
    @pointerenter="hovered = $event.pointerType === 'mouse'" @pointerleave="hovered = false"
    @touchstart.passive="pauseForManualBrowse" @touchend.passive="pauseForManualBrowse" @wheel.passive="pauseForWheel"
    @focusin="focusIn" @focusout="focusOut" @keydown.left.prevent="turn(-1)" @keydown.right.prevent="turn(1)">
    <div class="daily-stills__track">
      <ol v-for="copy in loops ? 2 : 1" :key="copy" :ref="node => { if (copy === 1) original = node as HTMLOListElement | undefined }"
        :start="items[0]?.rank" class="daily-stills__row" :aria-hidden="copy === 2 ? true : undefined">
        <li v-for="item in films" :key="item.movie.movie_id" :value="item.rank" class="daily-stills__card">
          <RouterLink class="daily-stills__link" :to="movieLocation(route, item.movie.movie_id)"
            :tabindex="copy === 2 ? -1 : undefined" :aria-label="`查看${item.movie.title}`">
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
</template>
