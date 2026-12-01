<script setup lang="ts">
import { X } from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { movieBackground } from '../movieLocation'
import MovieDetails from './MovieDetails.vue'

defineProps<{ movieId: number }>()
const route = useRoute()
const router = useRouter()
const dialog = ref<HTMLDialogElement>()
const scrollArea = ref<HTMLElement>()
let trigger: HTMLElement | null = null
let dismissing = false
const action = computed(() => route.query.filmAction === 'rate' ? 'rate' : route.query.filmAction === 'feedback' ? 'feedback' : undefined)

function dismiss() {
  if (dismissing) return
  dismissing = true
  const background = movieBackground(route)
  if (window.history.state?.back === router.resolve(background).fullPath) {
    router.back()
  } else {
    void router.replace(background)
  }
}

onMounted(() => {
  trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null
  dialog.value?.showModal()
})
onBeforeUnmount(() => {
  dialog.value?.close()
  if (trigger?.isConnected) trigger.focus({ preventScroll: true })
})
watch(() => route.query.film, () => {
  if (scrollArea.value) scrollArea.value.scrollTop = 0
  dialog.value?.querySelector<HTMLButtonElement>('.movie-dialog__toolbar button')?.focus({ preventScroll: true })
}, { flush: 'post' })
</script>

<template>
  <dialog ref="dialog" class="movie-dialog" aria-label="电影详情" @cancel.prevent="dismiss" @click.self="dismiss">
    <div ref="scrollArea" class="movie-dialog__scroll">
      <div class="movie-dialog__toolbar">
        <RouterLink :to="{ name: 'movie', params: { movieId } }">在独立页面打开</RouterLink>
        <button type="button" aria-label="关闭电影详情" autofocus @click="dismiss"><X :size="22" aria-hidden="true" /></button>
      </div>
      <MovieDetails :movie-id="movieId" :action="action" />
    </div>
  </dialog>
</template>
