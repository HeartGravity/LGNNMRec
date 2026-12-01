<script setup lang="ts">
import { ChevronLeft } from 'lucide-vue-next'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import MovieDetails from '../components/MovieDetails.vue'

const route = useRoute()
const id = computed(() => Number(route.params.movieId))
</script>

<template>
  <div class="movie-page content-page">
    <RouterLink :to="{ name: 'catalog' }" class="back-link"><ChevronLeft :size="18" /> 电影库</RouterLink>
    <MovieDetails :movie-id="id" page />
  </div>
</template>
