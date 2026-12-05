<script setup lang="ts">
import { gsap } from 'gsap'
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { catalogYears } from '../catalog'
import CatalogGenrePicker from './CatalogGenrePicker.vue'

type Side = 'years' | 'genres'
const active = defineModel<Side | null>({ required: true })
defineProps<{ yearIndex: number; genre: string }>()
const emit = defineEmits<{ selectYears: [index: number]; selectGenre: [genre: string] }>()
const manual = ref(false)
const reduced = ref(false)
const yearTrigger = ref<HTMLButtonElement>()
const genreTrigger = ref<HTMLButtonElement>()
const yearPanel = ref<HTMLElement>()
const genrePicker = ref<InstanceType<typeof CatalogGenrePicker>>()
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
  const offset = element.classList.contains('catalog-side__options--years') ? -36 : 36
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
  if (event.pointerType === 'mouse' && active.value === side && !manual.value) void close(false)
}
async function open(side: Side) {
  manual.value = true
  active.value = side
  await nextTick()
  if (side === 'genres') genrePicker.value?.focus()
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
function selectGenre(genre: string) {
  emit('selectGenre', genre)
  void close()
}
</script>

<template>
  <Teleport to="body">
    <Transition name="catalog-shade">
      <div v-if="active" class="catalog-shade" :class="`catalog-shade--${active}`" aria-hidden="true" @click="close()" />
    </Transition>
    <div class="catalog-side catalog-side--left" :class="{ 'is-open': active === 'years' }"
      @pointerenter="enter('years', $event)" @pointerleave="leave('years', $event)" @keydown.esc.stop="close(true)">
      <button ref="yearTrigger" class="catalog-edge-tab" type="button" :aria-label="active === 'years' ? '收起年份筛选' : '展开年份筛选'"
        aria-controls="catalog-years-panel" :aria-expanded="active === 'years'" @click="active === 'years' ? close(true) : open('years')">
        <span aria-hidden="true">&lt;</span> 年份
      </button>
      <Transition :css="false" @enter="(element, done) => animatePanel(element, done, true)" @leave="(element, done) => animatePanel(element, done, false)"
        @enter-cancelled="cancelAnimation" @leave-cancelled="cancelAnimation">
        <aside v-if="active === 'years'" id="catalog-years-panel" ref="yearPanel" class="catalog-side__options catalog-side__options--years"
          aria-label="上映年份">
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
      <button ref="genreTrigger" class="catalog-edge-tab" type="button" :aria-label="active === 'genres' ? '收起题材筛选' : '展开题材筛选'"
        aria-controls="catalog-genres-panel" :aria-expanded="active === 'genres'" @click="active === 'genres' ? close(true) : open('genres')">
        <span aria-hidden="true">&gt;</span> 题材
      </button>
      <Transition :css="false" @enter="(element, done) => animatePanel(element, done, true)" @leave="(element, done) => animatePanel(element, done, false)"
        @enter-cancelled="cancelAnimation" @leave-cancelled="cancelAnimation">
        <aside v-if="active === 'genres'" id="catalog-genres-panel" class="catalog-side__options catalog-side__options--genres" aria-label="电影题材"
          @wheel.prevent="genrePicker?.roll($event)">
          <CatalogGenrePicker ref="genrePicker" :genre="genre" @select="selectGenre" />
          <p class="catalog-side__hint"><span>滚动或悬停预览，点击中间确认</span><span>点按上下题材预览，点按中间确认</span></p>
        </aside>
      </Transition>
    </div>
  </Teleport>
</template>
