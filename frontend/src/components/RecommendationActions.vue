<script setup lang="ts">
import { Heart, Info, Star, X } from 'lucide-vue-next'
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorMessage } from '../api/client'
import { changePreference } from '../api/preferences'
import { accountContext } from '../api/session'
import type { Movie } from '../api/types'
import { movieLocation } from '../movieLocation'

const props = defineProps<{ movie: Movie; duplicate?: boolean }>()
defineEmits<{ dismiss: [] }>()
const route = useRoute()
const pending = ref(false)
const message = ref('')
const failed = ref(false)

watch([accountContext, () => props.movie.movie_id], () => {
  pending.value = false
  message.value = ''
  failed.value = false
})

async function favorite() {
  if (pending.value) return
  const context = accountContext.value
  const id = props.movie.movie_id
  const isCurrent = () => context === accountContext.value && id === props.movie.movie_id
  pending.value = true
  failed.value = false
  message.value = ''
  try {
    const saved = await changePreference(id, value => ({ is_favorite: !value.is_favorite, is_disliked: false, is_hidden: false }))
    if (isCurrent()) message.value = saved.is_favorite ? '已收藏' : '已取消收藏'
  } catch (cause) {
    if (isCurrent()) {
      failed.value = true
      message.value = errorMessage(cause, '收藏失败，请重试。')
    }
  } finally {
    if (isCurrent()) pending.value = false
  }
}
</script>

<template>
  <div class="daily-card-actions">
    <RouterLink :to="movieLocation(route, movie.movie_id)" :tabindex="duplicate ? -1 : undefined" :aria-label="`查看详情 · ${movie.title}`" title="查看详情"><Info :size="16" aria-hidden="true" /></RouterLink>
    <button type="button" :tabindex="duplicate ? -1 : undefined" :aria-label="`喜欢 / 收藏 · ${movie.title}`" title="喜欢 / 收藏" :disabled="pending" @click="favorite"><Heart :size="16" aria-hidden="true" /></button>
    <RouterLink :to="movieLocation(route, movie.movie_id, 'rate')" :tabindex="duplicate ? -1 : undefined" :aria-label="`快速评分 · ${movie.title}`" title="快速评分"><Star :size="16" aria-hidden="true" /></RouterLink>
    <button type="button" :tabindex="duplicate ? -1 : undefined" :aria-label="`不感兴趣 · ${movie.title}`" title="不感兴趣" @click="$emit('dismiss')"><X :size="16" aria-hidden="true" /></button>
  </div>
  <p v-if="message" class="daily-card-action-status" :class="{ 'daily-card-action-status--error': failed }" :role="failed ? 'alert' : 'status'">{{ message }}</p>
</template>
