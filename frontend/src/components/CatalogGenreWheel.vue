<script setup lang="ts">
import { gsap } from 'gsap'
import { ChevronDown } from 'lucide-vue-next'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { genreLabel } from '../catalog'

const props = defineProps<{ genre: string; reduced: boolean }>()
const emit = defineEmits<{ select: [genre: string, close: boolean] }>()
const genres = ['', 'Action', 'Comedy', 'Drama', 'Sci-Fi', 'Mystery', 'Romance', 'Animation'] as const
const step = 360 / genres.length
const wheel = ref<HTMLElement>()
const rotor = ref<HTMLElement>()
const turn = ref<number>(Math.max(0, genres.findIndex(genre => genre === props.genre)))
const index = computed(() => (Math.round(turn.value) % genres.length + genres.length) % genres.length)
const activeGenre = computed(() => genres[index.value] ?? '')
const activeLabel = computed(() => activeGenre.value ? genreLabel(activeGenre.value) : '全部')
const dragging = ref(false)
let gesture: { id: number; angle: number; total: number; start: number } | undefined
let suppressClick = false
let timer: number | undefined
let wheelDelta = 0

function moveTo(next: number) {
  const distance = (next - index.value + genres.length) % genres.length
  turn.value = Math.round(turn.value) + (distance > genres.length / 2 ? distance - genres.length : distance)
}

watch(() => props.genre, value => {
  if (timer === undefined && !gesture) moveTo(Math.max(0, genres.findIndex(genre => genre === value)))
})
watch([turn, rotor, dragging, () => props.reduced], (_, previous, cleanup) => {
  const element = rotor.value
  if (!element) return
  const rotation = { '--wheel-rotation': `${-turn.value * step}deg` }
  if (dragging.value || props.reduced || previous[1] !== element) gsap.set(element, rotation)
  else {
    const tween = gsap.to(element, { ...rotation, ease: 'power2.out', duration: .27, overwrite: true })
    cleanup(() => { tween.kill() })
  }
}, { flush: 'post' })

function clearPending() {
  window.clearTimeout(timer)
  timer = undefined
}
function commit(close = false) {
  clearPending()
  if (close || activeGenre.value !== props.genre) emit('select', activeGenre.value, close)
}
function flush() { if (timer !== undefined) commit() }
defineExpose({ flush, focus: () => wheel.value?.focus({ preventScroll: true }) })
onBeforeUnmount(clearPending)

function roll(event: WheelEvent) {
  if (gesture) return
  wheelDelta += (event.deltaY || event.deltaX) * (event.deltaMode ? 30 : 1)
  if (Math.abs(wheelDelta) < 28) return
  turn.value = Math.round(turn.value) + Math.sign(wheelDelta)
  wheelDelta = 0
  clearPending()
  timer = window.setTimeout(commit, 165)
}

function choose(index: number, event: MouseEvent) {
  if (suppressClick && event.detail > 0) return
  moveTo(index)
  commit(true)
}

function onKey(event: KeyboardEvent) {
  if (!['ArrowLeft', 'ArrowUp', 'ArrowRight', 'ArrowDown'].includes(event.key)) return
  event.preventDefault()
  turn.value = Math.round(turn.value) + (['ArrowLeft', 'ArrowUp'].includes(event.key) ? -1 : 1)
  commit()
}

function angleAt(event: PointerEvent) {
  const bounds = wheel.value!.getBoundingClientRect()
  return Math.atan2(event.clientY - bounds.y - bounds.height / 2, event.clientX - bounds.x - bounds.width / 2)
}

function startDrag(event: PointerEvent) {
  if (event.button !== 0 || gesture) return
  suppressClick = false
  flush()
  gesture = { id: event.pointerId, angle: angleAt(event), total: 0, start: Math.round(turn.value) }
}

function drag(event: PointerEvent) {
  if (!gesture || gesture.id !== event.pointerId) return
  const angle = angleAt(event)
  const difference = angle - gesture.angle
  gesture.angle = angle
  gesture.total += Math.atan2(Math.sin(difference), Math.cos(difference))
  if (!dragging.value && Math.abs(gesture.total) < .1) return
  if (!dragging.value) wheel.value?.setPointerCapture(event.pointerId)
  dragging.value = true
  turn.value = gesture.start - gesture.total / (2 * Math.PI / genres.length)
}

function endDrag(event: PointerEvent, cancelled = false) {
  if (!gesture || gesture.id !== event.pointerId) return
  const moved = dragging.value
  const start = gesture.start
  gesture = undefined
  dragging.value = false
  suppressClick = moved
  if (!moved) return
  turn.value = cancelled ? start : Math.round(turn.value)
  if (!cancelled) commit()
}

function leaveWheel(event: PointerEvent) {
  if (!dragging.value) endDrag(event, true)
}
</script>

<template>
  <div ref="wheel" class="catalog-wheel" :class="{ 'is-dragging': dragging }" tabindex="0" role="group" aria-label="电影题材转盘"
    @wheel.prevent="roll" @keydown="onKey" @pointerdown="startDrag" @pointermove="drag"
    @pointerup="endDrag($event)" @pointercancel="endDrag($event, true)" @pointerleave="leaveWheel">
    <div ref="rotor" class="catalog-wheel__rotor">
      <button v-for="(genre, position) in genres" :key="genre" type="button" class="catalog-wheel__option"
        :style="{ '--segment-angle': position * step + 'deg' }" :aria-pressed="index === position" @click="choose(position, $event)">
        {{ genre ? genreLabel(genre) : '全部' }}
      </button>
    </div>
    <span class="catalog-wheel__marker" aria-hidden="true"><ChevronDown :size="19" /></span>
    <output class="catalog-wheel__hub" aria-live="polite">{{ activeLabel }}</output>
  </div>
</template>
