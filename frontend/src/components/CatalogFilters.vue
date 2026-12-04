<script setup lang="ts">
import { gsap } from 'gsap'
import { CalendarRange, Disc3, X } from 'lucide-vue-next'
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { catalogYears } from '../catalog'
import CatalogGenreWheel from './CatalogGenreWheel.vue'

type Side = 'years' | 'genres'
const active = defineModel<Side | null>({ required: true })
defineProps<{ yearIndex: number; genre: string }>()
const emit = defineEmits<{ selectYears: [index: number]; selectGenre: [genre: string] }>()
const manual = ref(false)
const reduced = ref(false)
const yearTrigger = ref<HTMLButtonElement>()
const genreTrigger = ref<HTMLButtonElement>()
const yearPanel = ref<HTMLElement>()
const wheel = ref<InstanceType<typeof CatalogGenreWheel>>()
let motion: ReturnType<typeof gsap.matchMedia> | undefined
const animating = new Set<Element>()

onMounted(() => {
  motion = gsap.matchMedia()
  motion.add({ reduce: '(prefers-reduced-motion: reduce)', animate: '(prefers-reduced-motion: no-preference)' }, context => {
    reduced.value = Boolean(context.conditions?.reduce)
  })
})
onBeforeUnmount(() => {
  motion?.revert()
  for (const element of animating) gsap.killTweensOf(element)
})

function animatePanel(element: Element, done: () => void, opening: boolean) {
  if (reduced.value) { done(); return }
  const offset = element.classList.contains('catalog-side__panel--years') ? -46 : 46
  animating.add(element)
  const finish = () => { animating.delete(element); done() }
  if (opening) gsap.fromTo(element, { x: offset, opacity: 0 }, { x: 0, opacity: 1, duration: .25, ease: 'power2.out', onComplete: finish })
  else gsap.to(element, { x: offset, opacity: 0, duration: .18, ease: 'power2.in', onComplete: finish, overwrite: true })
}
function cancelAnimation(element: Element) {
  gsap.killTweensOf(element)
  animating.delete(element)
}

function enter(side: Side, event: PointerEvent) {
  if (event.pointerType === 'mouse' && !manual.value) active.value = side
}
function leave(side: Side, event: PointerEvent) {
  if (event.pointerType !== 'mouse' || active.value !== side || manual.value) return
  if (side === 'genres') wheel.value?.flush()
  void close(false)
}
async function open(side: Side) {
  manual.value = true
  active.value = side
  await nextTick()
  if (side === 'genres') wheel.value?.focus()
  else (yearPanel.value?.querySelector<HTMLElement>('[aria-pressed="true"]')
    ?? yearPanel.value?.querySelector<HTMLElement>('.catalog-years__option'))?.focus({ preventScroll: true })
}
async function close(restore = manual.value) {
  const side = active.value
  active.value = null
  manual.value = false
  if (!side || !restore) return
  await nextTick()
  const trigger = side === 'years' ? yearTrigger.value : genreTrigger.value
  trigger?.focus({ preventScroll: true })
}

function selectYears(index: number, event: MouseEvent) {
  emit('selectYears', index)
  void close(manual.value || event.detail === 0)
}
function selectGenre(genre: string, collapse: boolean) {
  emit('selectGenre', genre)
  if (collapse) void close()
}
</script>

<template>
  <Teleport to="body">
    <Transition name="catalog-shade"><div v-if="active" class="catalog-shade" aria-hidden="true" @click="close()" /></Transition>
    <div class="catalog-side catalog-side--left" :class="{ 'is-open': active === 'years' }"
      @pointerenter="enter('years', $event)" @pointerleave="leave('years', $event)" @keydown.esc.stop="close(true)">
      <button v-show="active !== 'years'" ref="yearTrigger" class="catalog-edge-tab" type="button" aria-label="展开年份筛选"
        aria-controls="catalog-years-panel" :aria-expanded="active === 'years'" @click="open('years')">
        <CalendarRange :size="17" aria-hidden="true" /><span>年份</span>
      </button>
      <Transition :css="false" @enter="(element, done) => animatePanel(element, done, true)" @leave="(element, done) => animatePanel(element, done, false)"
        @enter-cancelled="cancelAnimation" @leave-cancelled="cancelAnimation">
        <aside v-if="active === 'years'" id="catalog-years-panel" ref="yearPanel" class="catalog-side__panel catalog-side__panel--years"
          aria-labelledby="catalog-years-title">
          <header class="catalog-side__header">
            <h2 id="catalog-years-title">上映年份</h2>
            <button type="button" class="catalog-side__close" aria-label="收起年份筛选" @click="close(true)"><X :size="19" aria-hidden="true" /></button>
          </header>
          <ul class="catalog-years" aria-label="上映年份区间">
            <li v-for="(option, index) in catalogYears" :key="option.label">
              <button type="button" class="catalog-years__option" :aria-pressed="index === yearIndex" @click="selectYears(index, $event)">{{ option.label }}</button>
            </li>
          </ul>
        </aside>
      </Transition>
    </div>
    <div class="catalog-side catalog-side--right" :class="{ 'is-open': active === 'genres' }"
      @pointerenter="enter('genres', $event)" @pointerleave="leave('genres', $event)" @keydown.esc.stop="close(true)">
      <button v-show="active !== 'genres'" ref="genreTrigger" class="catalog-edge-tab" type="button" aria-label="展开题材筛选"
        aria-controls="catalog-genres-panel" :aria-expanded="active === 'genres'" @click="open('genres')">
        <Disc3 :size="17" aria-hidden="true" /><span>题材</span>
      </button>
      <Transition :css="false" @enter="(element, done) => animatePanel(element, done, true)" @leave="(element, done) => animatePanel(element, done, false)"
        @enter-cancelled="cancelAnimation" @leave-cancelled="cancelAnimation">
        <aside v-if="active === 'genres'" id="catalog-genres-panel" class="catalog-side__panel catalog-side__panel--genres"
          aria-labelledby="catalog-genres-title">
          <header class="catalog-side__header">
            <h2 id="catalog-genres-title">电影题材</h2>
            <button type="button" class="catalog-side__close" aria-label="收起题材筛选" @click="close(true)"><X :size="19" aria-hidden="true" /></button>
          </header>
          <CatalogGenreWheel ref="wheel" :genre="genre" :reduced="reduced" @select="selectGenre" />
          <p class="catalog-side__hint">滚动、拖动或点选题材</p>
        </aside>
      </Transition>
    </div>
  </Teleport>
</template>
