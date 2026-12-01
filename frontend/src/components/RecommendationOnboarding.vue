<script setup lang="ts">
import { Check, Clapperboard, Heart, Search, Sparkles } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { api, errorMessage } from '../api/client'
import { accountContext, saveOnboarding, session } from '../api/session'
import type { Movie, Page } from '../api/types'
import { genreLabel } from '../catalog'
import { useRequest } from '../composables/useRequest'
import PosterImage from './PosterImage.vue'
import RequestState from './RequestState.vue'

const genreOptions = useRequest(() => 'onboarding-genres', signal => api<string[]>('/movies/genres', { signal }))
const step = ref(1)
const genres = ref([...(session.me?.user.preferred_genres ?? [])])
const favorites = ref<Movie[]>([])
const maxFavorites = 12
const term = ref('')
const query = ref('')
const filter = ref('')
const busy = ref(false)
const error = ref('')
const status = ref('')
const selectedIds = computed(() => new Set(favorites.value.map(movie => movie.movie_id)))
const seedLookup = useRequest(() => [step.value, query.value, filter.value], signal => step.value === 2
  ? api<Page<Movie>>('/movies', {
      signal, params: {
        model_only: true, has_poster: query.value ? undefined : true, page_size: 12, q: query.value || undefined,
        sort: query.value ? 'relevance' : 'popular', genre: filter.value || undefined,
      },
    })
  : Promise.resolve(null))
watch(term, (value, _, cleanup) => {
  const debounce = window.setTimeout(() => { query.value = value.trim() }, 240)
  cleanup(() => window.clearTimeout(debounce))
})

function toggleGenre(genre: string) {
  genres.value = genres.value.includes(genre) ? genres.value.filter(item => item !== genre) : [...genres.value, genre]
  if (!genres.value.includes(filter.value)) filter.value = ''
}
function toggleMovie(movie: Movie) {
  if (selectedIds.value.has(movie.movie_id)) favorites.value = favorites.value.filter(item => item.movie_id !== movie.movie_id)
  else if (favorites.value.length < maxFavorites) favorites.value = [...favorites.value, movie]
  else { status.value = `最多选择 ${maxFavorites} 部电影。`; return }
  status.value = ''
}
async function finish() {
  if (busy.value) return
  const context = accountContext.value
  busy.value = true
  error.value = ''
  try {
    await saveOnboarding(genres.value, favorites.value.map(movie => movie.movie_id))
  } catch (cause) {
    if (accountContext.value === context) error.value = errorMessage(cause, '保存偏好失败，请重试。')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="recommend-onboarding surface" aria-labelledby="onboarding-title">
    <header class="recommend-onboarding__header">
      <span class="recommend-onboarding__icon"><Sparkles :size="23" aria-hidden="true" /></span>
      <div><h2 id="onboarding-title">从你的片单开始</h2><p>（{{ step }} / 2）{{ step === 1 ? '挑选感兴趣的题材' : '选几部喜欢的电影' }}</p></div>
    </header>

    <div v-if="step === 1" class="recommend-onboarding__body">
      <RequestState v-if="!genreOptions.data.value" :loading="genreOptions.loading.value" :error="genreOptions.error.value" @retry="genreOptions.retry" />
      <div v-else class="recommend-onboarding__genres filter-pills" role="group" aria-label="喜欢的题材">
        <button v-for="genre in genreOptions.data.value.filter(item => item !== '(no genres listed)')" :key="genre" type="button" class="filter-pill"
          :class="{ active: genres.includes(genre) }" :aria-pressed="genres.includes(genre)" @click="toggleGenre(genre)">
          <Check v-if="genres.includes(genre)" :size="15" aria-hidden="true" /> {{ genreLabel(genre) }}
        </button>
      </div>
      <div class="recommend-onboarding__footer">
        <span>{{ genres.length }} 个题材</span>
        <button type="button" class="button-primary" @click="step = 2">选择喜欢的电影</button>
      </div>
    </div>

    <div v-else class="recommend-onboarding__body">
      <div class="recommend-onboarding__tools">
        <label class="glass-search recommend-onboarding__search"><Search :size="17" aria-hidden="true" />
          <input v-model="term" :disabled="busy" type="search" aria-label="搜索喜欢的电影" maxlength="120" placeholder="搜索中英文片名…" />
        </label>
        <select v-if="genres.length" v-model="filter" class="recommend-select" :disabled="busy" aria-label="按所选题材筛选电影">
          <option value="">全部题材</option><option v-for="genre in genres" :key="genre" :value="genre">{{ genreLabel(genre) }}</option>
        </select>
      </div>
      <div v-if="favorites.length" class="recommend-onboarding__selected" aria-label="已选择的电影">
        <button v-for="film in favorites" :key="film.movie_id" type="button" :disabled="busy" :aria-label="`移除${film.title}`" @click="toggleMovie(film)">{{ film.title }} ×</button>
      </div>
      <div v-if="seedLookup.data.value?.items.length" class="recommend-seeds">
        <button v-for="film in seedLookup.data.value.items" :key="film.movie_id" type="button" class="recommend-seed" :disabled="busy"
          :aria-pressed="selectedIds.has(film.movie_id)" :aria-label="`选择${film.title}`" @click="toggleMovie(film)">
          <PosterImage :title="film.title" :src="film.poster_url" :alternate="film.alternate_poster_url" size="w185" />
          <span class="recommend-seed__heart"><Check v-if="selectedIds.has(film.movie_id)" :size="15" /><Heart v-else :size="15" /></span>
          <strong>{{ film.title }}</strong>
        </button>
      </div>
      <RequestState v-else :loading="seedLookup.loading.value" :error="seedLookup.error.value" empty="暂无符合条件的电影。" @retry="seedLookup.retry" />

      <div class="recommend-onboarding__footer">
        <button type="button" class="button-subtle" :disabled="busy" @click="step = 1">返回题材</button>
        <span role="status">{{ status || `已选 ${favorites.length} / ${maxFavorites} 部电影` }}</span>
        <button type="button" class="button-primary" :disabled="busy" @click="finish"><Clapperboard :size="16" aria-hidden="true" /> {{ busy ? '正在保存…' : favorites.length || genres.length ? '开启我的推荐' : '先看热门推荐' }}</button>
      </div>
      <p v-if="error" class="inline-error" role="alert">{{ error }}</p>
    </div>
  </section>
</template>
