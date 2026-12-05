<script setup lang="ts">
import { Heart, Info, Star, X } from 'lucide-vue-next'
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { errorMessage } from '../api/client'
import { changePreference } from '../api/preferences'
import { accountContext } from '../api/session'
import type { Movie } from '../api/types'
import { genreLabel } from '../catalog'
import { movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'

const props = defineProps<{ movie: Movie; rank?: number; eager?: boolean; curated?: boolean; dismissible?: boolean; combinedRating?: number | null }>()
const emit = defineEmits<{ dismiss: [] }>()
const route = useRoute()
const router = useRouter()
const pending = ref(false)
const message = ref('')
const failed = ref(false)
watch(accountContext, () => { message.value = ''; failed.value = false; pending.value = false })

async function favorite() {
  if (pending.value) return
  const context = accountContext.value
  if (!context) {
    await router.push(movieLocation(route, props.movie.movie_id, 'feedback'))
    return
  }
  pending.value = true
  message.value = ''
  failed.value = false
  try {
    const saved = await changePreference(props.movie.movie_id, current => current.is_favorite
      ? { is_favorite: false } : { is_favorite: true, is_disliked: false })
    if (context === accountContext.value) message.value = saved.is_favorite ? '已收藏' : '已取消收藏'
  } catch (cause) {
    if (context === accountContext.value) {
      failed.value = true
      message.value = errorMessage(cause, '收藏失败，请重试。')
    }
  } finally {
    if (context === accountContext.value) pending.value = false
  }
}
</script>

<template>
  <article class="movie-card" :class="{ 'movie-card--curated': curated }">
    <RouterLink class="movie-card__link" :to="movieLocation(route, movie.movie_id)" :aria-label="`查看${movie.title}`">
      <div class="movie-card__art">
        <PosterImage :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url"
          :size="curated ? 'w342' : undefined" :eager="eager" />
        <span v-if="rank" class="movie-card__rank">#{{ rank }}</span>
        <span v-if="!curated && (combinedRating != null || movie.ml_avg_rating != null)" class="movie-card__score"
          :title="combinedRating != null ? '综合评分（满分 5 分）' : 'MovieLens 平均评分（满分 5 分）'">
          <Star :size="13" fill="currentColor" /> {{ combinedRating != null ? (combinedRating / 2).toFixed(2) : movie.ml_avg_rating?.toFixed(1) }}
        </span>
      </div>
      <span class="movie-card__title" :title="movie.title">{{ movie.title }}</span>
      <span class="movie-card__meta">
        {{ [movie.release_year, ...movie.genres.slice(0, 2).map(genreLabel)].filter(Boolean).join(' · ') }}
      </span>
      <span v-if="curated && (movie.ml_avg_rating != null || movie.tmdb_rating != null)" class="film-card__ratings">
        <span v-if="movie.ml_avg_rating != null" title="MovieLens 平均分（满分 5 分）">ML <strong>{{ movie.ml_avg_rating.toFixed(1) }}</strong></span>
        <span v-if="movie.tmdb_rating != null" title="TMDB 平均分（满分 10 分）">TMDB <strong>{{ movie.tmdb_rating.toFixed(1) }}</strong></span>
      </span>
    </RouterLink>
    <div v-if="curated" class="film-card__actions">
      <RouterLink v-if="!dismissible" :to="movieLocation(route, movie.movie_id)" :aria-label="`查看详情 · ${movie.title}`" title="查看详情"><Info :size="17" /></RouterLink>
      <button type="button" :aria-label="`收藏 · ${movie.title}`" title="收藏 / 取消收藏" :disabled="pending" @click="favorite"><Heart :size="17" /></button>
      <RouterLink :to="movieLocation(route, movie.movie_id, 'rate')" :aria-label="`快速评分 · ${movie.title}`" title="快速评分"><Star :size="17" /></RouterLink>
      <button v-if="dismissible" type="button" :aria-label="`不感兴趣 · ${movie.title}`" title="不感兴趣" @click="emit('dismiss')"><X :size="17" /></button>
    </div>
    <span v-if="message" class="film-card__message" :class="{ 'film-card__message--error': failed }" :role="failed ? 'alert' : 'status'">{{ message }}</span>
  </article>
</template>
