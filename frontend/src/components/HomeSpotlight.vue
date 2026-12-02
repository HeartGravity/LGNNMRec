<script setup lang="ts">
import { Pause, Play, Search, Ticket } from 'lucide-vue-next'
import { computed, nextTick, onDeactivated, ref } from 'vue'
import { session } from '../api/session'
import type { Movie } from '../api/types'
import MovieSearch from './MovieSearch.vue'
import PosterImage from './PosterImage.vue'

const props = defineProps<{ films: Movie[] }>()
const paused = ref(false)
const searchOpen = ref(false)
const search = ref<InstanceType<typeof MovieSearch>>()
const searchTrigger = ref<HTMLButtonElement>()
const posterCount = 40
const logoPath = `${import.meta.env.BASE_URL}movie-graph-logo`

function wallOrder(movieId: number) {
  return Math.imul(movieId ^ 0x19a4c2f, 0x45d9f3b) >>> 0
}

const wall = computed(() => {
  const films = props.films.filter(movie => movie.poster_url || movie.alternate_poster_url)
    .slice(0, posterCount)
    .sort((left, right) => wallOrder(left.movie_id) - wallOrder(right.movie_id) || left.movie_id - right.movie_id)
  return films.length ? Array.from({ length: posterCount }, (_, index) => films[index % films.length]) : []
})

async function toggleSearch(open: boolean) {
  searchOpen.value = open
  await nextTick()
  if (open) search.value?.focus()
  else searchTrigger.value?.focus({ preventScroll: true })
}

function escapeSearch(event: KeyboardEvent) {
  if (!searchOpen.value || event.isComposing) return
  event.preventDefault()
  void toggleSearch(false)
}

onDeactivated(() => { searchOpen.value = false })
</script>

<template>
  <section class="spotlight" :class="{ 'spotlight--searching': searchOpen }" aria-labelledby="spotlight-title"
    @keydown.esc="escapeSearch">
    <div v-if="wall.length" class="spotlight__wall" aria-hidden="true">
      <div class="spotlight__wall-angle">
        <div class="spotlight__wall-track" :class="{ 'spotlight__wall-track--paused': paused || searchOpen }">
          <div v-for="copy in 2" :key="copy" class="spotlight__wall-group">
            <PosterImage v-for="(movie, position) in wall" :key="position" :title="movie.title" :src="movie.poster_url"
              :alternate="movie.alternate_poster_url" size="w185" :eager="copy === 1" />
          </div>
        </div>
      </div>
    </div>
    <div class="spotlight__shade" aria-hidden="true"></div>

    <div class="app-frame spotlight__inner">
      <div class="spotlight__heading">
        <h1 id="spotlight-title">下一部，<span>看什么？</span></h1>
        <Transition name="spotlight-logo">
          <picture v-if="searchOpen" class="spotlight__logo" aria-hidden="true">
            <source media="(prefers-reduced-motion: reduce)" :srcset="`${logoPath}.png`" />
            <img :src="`${logoPath}-animated.gif`" alt="" width="512" height="512" decoding="async" />
          </picture>
        </Transition>
      </div>
      <div class="spotlight__actions">
        <div class="spotlight__toolbar">
          <div class="spotlight__trigger-slot">
            <Transition name="spotlight-trigger">
              <button v-show="!searchOpen" id="home-search-trigger" ref="searchTrigger" class="spotlight__trigger"
                type="button" aria-label="打开电影搜索" :aria-expanded="searchOpen" aria-controls="home-search-panel"
                @click="toggleSearch(true)">
                <Search :size="20" aria-hidden="true" />
              </button>
            </Transition>
          </div>
          <div v-if="!session.restoring" class="spotlight__access">
            <RouterLink v-if="session.me" :to="{ name: 'recommendations' }">
              <Ticket :size="16" aria-hidden="true" /> 每日推荐
            </RouterLink>
            <RouterLink v-else :to="{ name: 'account', query: { next: '/' } }">
              <Ticket :size="16" aria-hidden="true" /> 登录 / 注册
            </RouterLink>
          </div>
        </div>
        <Transition name="spotlight-search">
          <MovieSearch v-if="searchOpen" id="home-search-panel" ref="search" prominent @back="toggleSearch(false)" />
        </Transition>
      </div>
      <button v-if="wall.length" class="spotlight__motion" type="button" :aria-label="paused ? '播放海报墙' : '暂停海报墙'"
        :title="paused ? '播放海报墙' : '暂停海报墙'" @click="paused = !paused">
        <Play v-if="paused" :size="15" aria-hidden="true" /><Pause v-else :size="15" aria-hidden="true" />
      </button>
    </div>
  </section>
</template>
