<script setup lang="ts">
import { Star } from 'lucide-vue-next'
import { genreLabel } from '../catalog'
import type { Movie } from '../api/types'
import PosterImage from './PosterImage.vue'

defineProps<{ movie: Movie; rank?: number; eager?: boolean }>()
</script>

<template>
  <RouterLink
    :to="{ name: 'movie', params: { movieId: movie.movie_id } }"
    class="movie-card"
    :aria-label="`查看${movie.title}`"
  >
    <div class="movie-card__art">
      <PosterImage :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url" :eager="eager" />
      <span v-if="rank" class="movie-card__rank">#{{ rank }}</span>
      <span v-if="movie.ml_avg_rating !== null" class="movie-card__score" title="MovieLens 平均评分">
        <Star :size="13" fill="currentColor" />
        {{ movie.ml_avg_rating.toFixed(1) }}
      </span>
    </div>
    <span class="movie-card__title" :title="movie.title">{{ movie.title }}</span>
    <span class="movie-card__meta">
      {{ [movie.release_year, ...movie.genres.slice(0, 2).map(genreLabel)].filter(Boolean).join(' · ') }}
    </span>
  </RouterLink>
</template>
