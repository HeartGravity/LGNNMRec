<script setup lang="ts">
import { ElButton, ElOption, ElSelect } from 'element-plus'
import { BookmarkCheck, ChevronLeft, EyeOff, Heart, Star, ThumbsDown } from 'lucide-vue-next'
import { computed, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, errorMessage } from '../api/client'
import { accountContext, session, sessionApi } from '../api/session'
import type { MovieDetail, Preference, PreferenceInput } from '../api/types'
import { backdropUrl, genreLabel } from '../catalog'
import PosterImage from '../components/PosterImage.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'

const route = useRoute()
const id = computed(() => Number(route.params.movieId))
const detail = useRequest(() => id.value, (signal) => api<MovieDetail>(`/movies/${id.value}`, { signal }))
const movie = detail.data
const background = computed(() => backdropUrl(movie.value?.backdrop_path))
const preference = useRequest(() => [id.value, accountContext.value], (signal) => (
  accountContext.value ? sessionApi<Preference>(`/me/movies/${id.value}/preference`, { signal }) : Promise.resolve(null)
))
const form = reactive<PreferenceInput>({ rating: null, is_favorite: false, is_disliked: false, watched: false, is_hidden: false })
const saving = ref(false)
const feedback = ref('')
const feedbackError = ref('')
const viewError = ref('')
let recordedContext = ''

watch(preference.data, (value) => {
  Object.assign(form, {
    rating: value?.rating ?? null, is_favorite: value?.is_favorite ?? false,
    is_disliked: value?.is_disliked ?? false, watched: Boolean(value?.watched_at), is_hidden: value?.is_hidden ?? false,
  })
  feedback.value = ''
  feedbackError.value = ''
})

async function recordView() {
  if (!movie.value || !accountContext.value) return
  const key = `${movie.value.movie_id}:${accountContext.value}`
  if (key === recordedContext) return
  recordedContext = key
  viewError.value = ''
  try {
    await sessionApi(`/movies/${movie.value.movie_id}/views`, { method: 'POST' })
  } catch {
    if (key === recordedContext) {
      recordedContext = ''
      viewError.value = '本次浏览记录保存失败。'
    }
  }
}
watch([movie, accountContext], recordView)
watch(id, () => { viewError.value = '' })

function togglePreference(key: 'is_favorite' | 'is_disliked' | 'watched' | 'is_hidden') {
  form[key] = !form[key]
  if (key === 'is_favorite' && form[key]) form.is_disliked = false
  if (key === 'is_disliked' && form[key]) form.is_favorite = false
  feedback.value = ''
}

async function savePreference() {
  if (saving.value || !preference.data.value) return
  const context = accountContext.value
  const movieId = id.value
  saving.value = true
  feedback.value = ''
  feedbackError.value = ''
  try {
    await sessionApi<Preference>(`/me/movies/${movieId}/preference`, { method: 'PUT', body: { ...form } })
    if (context === accountContext.value && movieId === id.value) feedback.value = '已保存观影反馈。'
  } catch (cause) {
    if (context === accountContext.value && movieId === id.value) feedbackError.value = errorMessage(cause)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <div class="detail-page content-page">
    <RouterLink :to="{ name: 'discover', hash: '#catalog' }" class="back-link"><ChevronLeft :size="18" /> 电影目录</RouterLink>
    <RequestState v-if="!movie" :loading="detail.loading.value" :error="detail.error.value" @retry="detail.retry" />
    <template v-else>
      <section class="detail-hero">
        <div class="detail-hero__background"><img v-if="background" :src="background" alt="" /></div>
        <div class="detail-hero__poster">
          <PosterImage :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url" eager />
        </div>
        <div class="detail-hero__content">
          <div class="detail-genres">
            <RouterLink v-for="genre in movie.genres" :key="genre" :to="{ name: 'discover', query: { genre }, hash: '#catalog' }">{{ genreLabel(genre) }}</RouterLink>
          </div>
          <h1>{{ movie.title }}</h1>
          <p v-if="movie.original_title !== movie.title" class="detail-original">{{ movie.original_title }}</p>
          <div class="detail-meta">
            <span v-if="movie.release_year">{{ movie.release_year }} 年</span>
            <span v-if="movie.runtime_minutes">{{ movie.runtime_minutes }} 分钟</span>
            <span v-if="movie.ml_avg_rating !== null" class="rating-label"><Star :size="16" fill="currentColor" /> {{ movie.ml_avg_rating.toFixed(2) }} / 5</span>
            <span v-if="movie.ml_rating_count">{{ movie.ml_rating_count.toLocaleString('zh-CN') }} 条 MovieLens 评分</span>
          </div>
          <h2>剧情简介</h2>
          <p>{{ movie.overview || '暂缺剧情简介。' }}</p>
          <dl v-if="movie.directors.length || movie.cast_names.length">
            <template v-if="movie.directors.length"><dt>导演</dt><dd>{{ movie.directors.join('、') }}</dd></template>
            <template v-if="movie.cast_names.length"><dt>主演</dt><dd>{{ movie.cast_names.slice(0, 8).join('、') }}</dd></template>
          </dl>
        </div>
      </section>

      <section class="surface feedback-panel" aria-labelledby="feedback-title">
        <h2 id="feedback-title">观影反馈</h2>
        <p v-if="session.me?.persona" class="muted">当前档案 · {{ session.me.persona.display_name }}</p>
        <template v-if="!session.me">
          <p class="muted">{{ session.restoring ? '正在读取登录状态…' : '登录或使用访客会话即可记录观影偏好。' }}</p>
          <RouterLink v-if="!session.restoring" class="button-primary" :to="{ name: 'account', query: { next: route.fullPath } }">登录或访客体验</RouterLink>
        </template>
        <RequestState v-else-if="!preference.data.value" :loading="preference.loading.value" :error="preference.error.value" @retry="preference.retry" />
        <template v-else>
          <div class="feedback-options">
            <button class="filter-pill" type="button" :class="{ active: form.is_favorite }" :aria-pressed="form.is_favorite" @click="togglePreference('is_favorite')"><Heart :size="16" /> 喜欢</button>
            <button class="filter-pill" type="button" :class="{ active: form.is_disliked }" :aria-pressed="form.is_disliked" @click="togglePreference('is_disliked')"><ThumbsDown :size="16" /> 不喜欢</button>
            <button class="filter-pill" type="button" :class="{ active: form.watched }" :aria-pressed="form.watched" @click="togglePreference('watched')"><BookmarkCheck :size="16" /> 已看</button>
            <button class="filter-pill" type="button" :class="{ active: form.is_hidden }" :aria-pressed="form.is_hidden" @click="togglePreference('is_hidden')"><EyeOff :size="16" /> 隐藏</button>
            <ElSelect :model-value="form.rating ?? 0" aria-label="我的评分" @change="form.rating = $event || null; feedback = ''">
              <ElOption :value="0" label="未评分" />
              <ElOption v-for="n in 10" :key="n" :value="n / 2" :label="`${(n / 2).toFixed(1)} 分`" />
            </ElSelect>
            <ElButton type="primary" :loading="saving" @click="savePreference">保存反馈</ElButton>
          </div>
          <p v-if="feedback" class="inline-success" role="status">{{ feedback }}</p>
          <p v-if="feedbackError" class="inline-error" role="alert">{{ feedbackError }}</p>
          <p v-if="viewError" class="inline-error">{{ viewError }} <button class="text-button" type="button" @click="recordView">重试</button></p>
        </template>
      </section>
    </template>
  </div>
</template>
