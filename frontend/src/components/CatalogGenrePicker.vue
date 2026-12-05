<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { genreLabel } from '../catalog'

const props = defineProps<{ genre: string }>()
const emit = defineEmits<{ select: [genre: string] }>()
const genres = ['', 'Action', 'Comedy', 'Drama', 'Sci-Fi', 'Mystery', 'Romance', 'Animation'] as const
const slots = [-1, 0, 1] as const
type Slot = typeof slots[number]
const picker = ref<HTMLElement>()
const current = ref(Math.max(0, genres.findIndex(genre => genre === props.genre)))
let wheelDelta = 0
let lastWheelStep = -Infinity

const size = genres.length
const wrap = (value: number) => (value % size + size) % size
const genreAt = (offset: number) => genres[wrap(current.value + offset)] ?? ''
const labelOf = (genre: string) => genre ? genreLabel(genre) : '全部'
const visibleSlots = computed(() => slots.map(offset => ({ offset, genre: genreAt(offset) })))
const currentLabel = computed(() => labelOf(genreAt(0)))

watch(() => props.genre, genre => { current.value = Math.max(0, genres.findIndex(option => option === genre)) })

function positionOf(index: number) {
  const half = size / 2
  return Math.max(-2, Math.min(2, wrap(index - current.value + half) - half))
}

function step(offset: number) {
  current.value = wrap(current.value + offset)
}

function roll(event: WheelEvent) {
  wheelDelta += (event.deltaY || event.deltaX) * (event.deltaMode === 0 ? 1 : 36)
  if (Math.abs(wheelDelta) < 35) return
  const direction = Math.sign(wheelDelta)
  wheelDelta = 0
  const now = performance.now()
  if (now - lastWheelStep < 90) return
  lastWheelStep = now
  step(direction)
}

function preview(offset: Slot, event: PointerEvent) {
  if (event.pointerType === 'mouse' && offset !== 0) step(offset)
}

function choose(offset: Slot) {
  if (offset !== 0) step(offset)
  else emit('select', genreAt(0))
}

defineExpose({ roll, focus: () => picker.value?.querySelector<HTMLButtonElement>('button[data-slot="0"]')?.focus({ preventScroll: true }) })
</script>

<template>
  <div ref="picker" class="catalog-genre-picker" role="group" aria-label="电影题材选项"
    @keydown.up.prevent="step(-1)" @keydown.down.prevent="step(1)" @keydown.left.prevent="step(-1)" @keydown.right.prevent="step(1)">
    <span v-for="(genre, index) in genres" :key="genre" class="catalog-genre-picker__label" :data-slot="positionOf(index)" aria-hidden="true">
      {{ labelOf(genre) }}
    </span>
    <button v-for="{ offset, genre } in visibleSlots" :key="offset" class="catalog-genre-picker__hit" type="button" :data-slot="offset"
      :tabindex="offset === 0 ? 0 : -1" :aria-label="labelOf(genre)" :aria-pressed="genre === props.genre"
      :aria-description="offset === 0 ? '应用当前题材' : '预览题材'" @pointerenter="preview(offset, $event)" @click="choose(offset)" />
    <span class="sr-only" aria-live="polite">当前预览：{{ currentLabel }}</span>
  </div>
</template>
