<script setup lang="ts">
import { Target } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { DailyMovie } from '../api/daily'
import { backdropUrl, firstSentence, genreLabel, secondaryMovieTitle } from '../catalog'
import { movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'
import RecommendationActions from './RecommendationActions.vue'

const props = defineProps<{ item: DailyMovie; showHits: boolean; isNew: boolean }>()
defineEmits<{ dismiss: [] }>()
const route = useRoute()
const artFailed = ref(false)
const movie = computed(() => props.item.movie)
const image = computed(() => artFailed.value ? undefined : backdropUrl(movie.value.backdrop_path))
const secondary = computed(() => secondaryMovieTitle(movie.value))
const summary = computed(() => firstSentence(props.item.overview)
  || [movie.value.release_year, ...movie.value.genres.slice(0, 2).map(genreLabel),
    movie.value.runtime_minutes ? `${movie.value.runtime_minutes} 分钟` : null].filter(Boolean).join(' · '))
watch(() => movie.value.backdrop_path, () => { artFailed.value = false })
</script>

<template>
  <article class="daily-feature">
    <img v-if="image" class="daily-feature__image" :src="image" alt="" width="1280" height="720" decoding="async"
      :loading="item.rank <= 2 ? 'eager' : 'lazy'" @error="artFailed = true" />
    <div class="daily-feature__shade" aria-hidden="true"></div>
    <span class="daily-feature__rank" aria-hidden="true">#{{ item.rank }}</span>
    <div class="daily-feature__content">
      <div class="daily-feature__poster" aria-hidden="true"><PosterImage :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url"
        size="w185" :eager="item.rank <= 2" /></div>
      <div class="daily-feature__copy">
        <h3><RouterLink :to="movieLocation(route, movie.movie_id)" :title="movie.title">{{ movie.title }}</RouterLink></h3>
        <p v-if="secondary" class="daily-feature__original" :title="secondary">{{ secondary }}</p>
        <div v-if="(showHits && item.hit) || (isNew && !item.baseline_fill)" class="daily-feature__badges">
          <span v-if="showHits && item.hit" class="recommendation-hit"><Target :size="13" aria-hidden="true" /> Hit@20</span>
          <span v-if="isNew && !item.baseline_fill" class="recommendation-new">本次新增</span>
        </div>
        <p v-if="summary" class="daily-feature__summary" :title="summary">{{ summary }}</p>
      </div>
    </div>
    <RecommendationActions :movie="movie" @dismiss="$emit('dismiss')" />
  </article>
</template>
