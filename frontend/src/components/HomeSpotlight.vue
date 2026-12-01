<script setup lang="ts">
import { Pause, Play, Ticket } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { session } from '../api/session'
import type { Movie } from '../api/types'
import MovieSearch from './MovieSearch.vue'
import PosterImage from './PosterImage.vue'

const props = defineProps<{ films: Movie[] }>()
const paused = ref(false)
const posterCount = 18

function wallOrder(movieId: number) {
  return Math.imul(movieId ^ 0x19a4c2f, 0x45d9f3b) >>> 0
}

const wall = computed(() => {
  const films = props.films.filter(movie => movie.poster_url || movie.alternate_poster_url)
    .sort((left, right) => wallOrder(left.movie_id) - wallOrder(right.movie_id) || left.movie_id - right.movie_id)
  return films.length ? Array.from({ length: posterCount }, (_, index) => films[index % films.length]) : []
})
</script>

<template>
  <section class="spotlight" aria-labelledby="spotlight-title">
    <div v-if="wall.length" class="spotlight__wall" aria-hidden="true">
      <div class="spotlight__wall-angle">
        <div class="spotlight__wall-track" :class="{ 'spotlight__wall-track--paused': paused }">
          <div v-for="copy in 2" :key="copy" class="spotlight__wall-group">
            <PosterImage v-for="(movie, position) in wall" :key="position" :title="movie.title" :src="movie.poster_url"
              :alternate="movie.alternate_poster_url" size="w185" eager />
          </div>
        </div>
      </div>
    </div>
    <div class="spotlight__shade" aria-hidden="true"></div>

    <div class="app-frame spotlight__inner">
      <p class="spotlight__label" lang="en">Light GNN Movie Recommendation</p>
      <h1 id="spotlight-title">下一部，<span>看什么？</span></h1>
      <MovieSearch prominent />
      <div class="spotlight__access">
        <RouterLink v-if="session.me" :to="{ name: 'recommendations' }">
          <Ticket :size="17" aria-hidden="true" /> 查看为你推荐的电影
        </RouterLink>
        <RouterLink v-else-if="!session.restoring" :to="{ name: 'account', query: { next: '/' } }">
          <Ticket :size="17" aria-hidden="true" /> 登录，获取个性化推荐
        </RouterLink>
      </div>
      <button v-if="wall.length" class="spotlight__motion" type="button" :aria-label="paused ? '播放海报墙' : '暂停海报墙'"
        :title="paused ? '播放海报墙' : '暂停海报墙'" @click="paused = !paused">
        <Play v-if="paused" :size="15" aria-hidden="true" /><Pause v-else :size="15" aria-hidden="true" />
      </button>
    </div>
  </section>
</template>
