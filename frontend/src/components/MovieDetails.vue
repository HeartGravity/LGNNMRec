<script setup lang="ts">
import { ElRate } from 'element-plus'
import { BookmarkCheck, Eye, EyeOff, Heart, Star, ThumbsDown } from 'lucide-vue-next'
import { computed, nextTick, ref, useId, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, errorMessage } from '../api/client'
import { modelChoice, modelChoiceReady } from '../api/models'
import { changePreference, readPreference } from '../api/preferences'
import { accountContext, enterAsGuest, session } from '../api/session'
import type { MovieDetail, PreferenceInput, SimilarMovies } from '../api/types'
import { backdropUrl, genreLabel, secondaryMovieTitle } from '../catalog'
import { useRequest } from '../composables/useRequest'
import { useMovieVisit } from '../composables/useMovieVisit'
import { movieIdFromQuery, type FilmAction } from '../movieLocation'
import MovieCard from './MovieCard.vue'
import PosterImage from './PosterImage.vue'
import RequestState from './RequestState.vue'
import './movieDetails.css'

const props = defineProps<{ movieId: number; action?: FilmAction; page?: boolean }>()
const route = useRoute()
const detail = useRequest(() => props.movieId, signal => api<MovieDetail>(`/movies/${props.movieId}`, { signal }))
const movie = detail.data
const backdrop = computed(() => backdropUrl(movie.value?.backdrop_path))
const backdropFailed = ref(false)
watch(backdrop, () => { backdropFailed.value = false })
const subtitles = computed(() => {
  const entry = movie.value
  if (!entry) return []
  return [...new Set([entry.title_zh, secondaryMovieTitle(entry), entry.original_title]
    .filter(title => title && title !== entry.title))]
})
const preference = useRequest(() => [props.movieId, accountContext.value], signal =>
  accountContext.value ? readPreference(props.movieId, signal) : Promise.resolve(null),
)
const similar = useRequest(() => [props.movieId, Boolean(movie.value), modelChoice.value, modelChoiceReady.value], signal =>
  movie.value && modelChoiceReady.value
    ? api<SimilarMovies>(`/movies/${props.movieId}/similar`, { signal, params: { top_k: 6, model_key: modelChoice.value || undefined } })
    : Promise.resolve(null),
)
const related = computed(() => similar.data.value?.items.filter(item =>
  similar.data.value?.source === 'model' || item.similarity_score > 0) ?? [])

const feedbackPanel = ref<HTMLElement>()
const feedbackTitleId = useId()
const relatedTitleId = useId()
const pending = ref(false)
const notice = ref('')
const feedbackError = ref('')
const visit = useMovieVisit(() => {
  if (props.page && movieIdFromQuery(route.query) !== null) return null
  return movie.value?.movie_id ?? null
})
const ownRating = computed(() => preference.data.value?.rating)
const baseline = computed(() => preference.data.value?.baseline_rating)
const displayedRating = computed(() => ownRating.value ?? baseline.value ?? 0)
const identity = computed(() => session.me?.persona?.display_name || session.me?.user.display_name)
const feedbackKey = computed(() => `${props.movieId}:${accountContext.value}`)

watch(feedbackKey, () => {
  pending.value = false
  notice.value = ''
  feedbackError.value = ''
})

watch(() => [props.action, props.movieId, Boolean(movie.value), Boolean(preference.data.value), session.restoring], async () => {
  if (!props.action || !movie.value || session.restoring || (session.me && !preference.data.value)) return
  await nextTick()
  const control = props.action === 'rate' ? feedbackPanel.value?.querySelector<HTMLElement>('[role="slider"]') : null
  const target = control ?? feedbackPanel.value
  target?.focus()
}, { flush: 'post' })

async function respond(edit: (value: PreferenceInput) => Partial<PreferenceInput>, message: string) {
  if (pending.value || !preference.data.value) return
  const key = feedbackKey.value
  pending.value = true
  notice.value = ''
  feedbackError.value = ''
  try {
    const result = await changePreference(props.movieId, edit)
    if (key === feedbackKey.value) {
      preference.data.value = result
      notice.value = message
    }
  } catch (cause) {
    if (key === feedbackKey.value) feedbackError.value = errorMessage(cause, '保存反馈失败，请重试。')
  } finally {
    if (key === feedbackKey.value) pending.value = false
  }
}

function setRating(value: number) {
  if (value === 0 && ownRating.value == null) return
  void respond(() => ({ rating: value || null }), value ? `已保存 ${value.toFixed(1)} 星` : '已清除个人评分')
}
type FeedbackFlag = 'is_favorite' | 'is_disliked' | 'watched' | 'is_hidden'
function flip(flag: FeedbackFlag, label: string) {
  const value = preference.data.value
  if (!value) return
  const enabled = flag === 'watched' ? Boolean(value.watched_at) : value[flag]
  const next = !enabled
  void respond(() => {
    if (flag === 'is_favorite' && next) return { is_favorite: true, is_disliked: false }
    if (flag === 'is_disliked' && next) return { is_disliked: true, is_favorite: false }
    return { [flag]: next }
  }, flag === 'is_hidden' && enabled ? '已恢复显示' : enabled ? `已取消${label}` : `已标记${label}`)
}
async function guest() {
  if (pending.value) return
  const id = props.movieId
  pending.value = true
  feedbackError.value = ''
  try {
    await enterAsGuest()
  } catch (cause) {
    if (id === props.movieId) feedbackError.value = errorMessage(cause, '访客会话暂时无法开启。')
  } finally {
    if (id === props.movieId) pending.value = false
  }
}
</script>

<template>
  <RequestState v-if="!movie" :loading="detail.loading.value" :error="detail.error.value"
    empty="暂无这部电影的资料。" @retry="detail.retry" />
  <article v-else class="film-details">
    <header class="film-details__hero">
      <img v-if="backdrop && !backdropFailed" :key="backdrop" class="film-details__backdrop" :src="backdrop"
        alt="" decoding="async" @error="backdropFailed = true" />
      <div class="film-details__hero-content">
        <PosterImage class="film-details__poster" :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url" eager />
        <div class="film-details__heading">
          <p class="film-details__facts">
            <span v-if="movie.release_year">{{ movie.release_year }}</span>
            <span v-if="movie.runtime_minutes">{{ movie.runtime_minutes }} 分钟</span>
            <span v-if="movie.genres.length">{{ movie.genres.slice(0, 3).map(genreLabel).join(' / ') }}</span>
          </p>
          <component :is="page ? 'h1' : 'h2'">{{ movie.title }}</component>
          <p v-if="subtitles.length" class="film-details__original">{{ subtitles.join(' · ') }}</p>
          <div class="film-details__scores">
            <span v-if="movie.ml_avg_rating != null"><Star :size="15" /> <span>MovieLens</span><strong>{{ movie.ml_avg_rating.toFixed(2) }} / 5</strong></span>
            <span v-if="movie.tmdb_rating != null"><span>TMDB</span><strong>{{ movie.tmdb_rating.toFixed(1) }} / 10</strong></span>
          </div>
          <p v-if="movie.ml_rating_count" class="film-details__rating-count">{{ movie.ml_rating_count.toLocaleString('zh-CN') }} 人在 MovieLens 评分</p>
        </div>
      </div>
    </header>

    <div class="film-details__body">
      <section ref="feedbackPanel" tabindex="-1" class="film-feedback surface" :aria-labelledby="feedbackTitleId">
        <div class="film-feedback__title">
          <h3 :id="feedbackTitleId">观影反馈</h3>
          <p v-if="identity" class="muted">{{ identity }}</p>
        </div>
        <p v-if="session.restoring" class="muted" role="status">正在读取观影身份…</p>
        <div v-else-if="!session.me" class="film-feedback__guest">
          <RouterLink class="button-subtle" :to="{ name: 'account', query: { next: route.fullPath } }">登录 / 注册</RouterLink>
          <button class="button-primary" type="button" :disabled="pending" @click="guest">以访客身份评分</button>
        </div>
        <RequestState v-else-if="!preference.data.value" :loading="preference.loading.value"
          :error="preference.error.value" @retry="preference.retry" />
        <template v-else>
          <div class="film-feedback__rating">
            <ElRate :model-value="displayedRating" :disabled="pending" allow-half
              aria-label="我的星级评分" :colors="['var(--rating)', 'var(--rating)', 'var(--rating)']"
              void-color="#777887" @update:model-value="setRating" />
            <strong>{{ displayedRating ? displayedRating.toFixed(1) + ' / 5' : '尚未评分' }}</strong>
            <span v-if="baseline != null" class="muted">Persona 基准 {{ baseline.toFixed(1) }} 星</span>
            <button v-if="ownRating != null" type="button" class="text-button" :disabled="pending" @click="setRating(0)">
              {{ baseline == null ? '清除评分' : '恢复基准评分' }}
            </button>
          </div>
          <div class="feedback-options">
            <button type="button" class="filter-pill" :class="{ active: preference.data.value.is_favorite }"
              :aria-pressed="preference.data.value.is_favorite" :disabled="pending" @click="flip('is_favorite', '喜欢')"><Heart :size="16" /> 喜欢 / 收藏</button>
            <button type="button" class="filter-pill" :class="{ active: preference.data.value.is_disliked }"
              :aria-pressed="preference.data.value.is_disliked" :disabled="pending" @click="flip('is_disliked', '不喜欢')"><ThumbsDown :size="16" /> 不喜欢</button>
            <button type="button" class="filter-pill" :class="{ active: preference.data.value.watched_at }"
              :aria-pressed="Boolean(preference.data.value.watched_at)" :disabled="pending" @click="flip('watched', '已看')"><BookmarkCheck :size="16" /> 已看</button>
            <button type="button" class="filter-pill" :class="{ active: preference.data.value.is_hidden }"
              :aria-pressed="preference.data.value.is_hidden" :disabled="pending" @click="flip('is_hidden', '隐藏')">
              <Eye v-if="preference.data.value.is_hidden" :size="16" /><EyeOff v-else :size="16" />
              {{ preference.data.value.is_hidden ? '恢复显示' : '隐藏' }}
            </button>
          </div>
        </template>
        <p v-if="notice" class="inline-success" role="status">{{ notice }} · 推荐将更新</p>
        <p v-if="feedbackError" class="inline-error" role="alert">{{ feedbackError }}</p>
        <p v-if="visit.error.value" class="inline-error">本次浏览记录保存失败。 <button type="button" class="text-button" @click="visit.retry">重试</button></p>
      </section>

      <section class="film-synopsis">
        <h3>剧情简介</h3>
        <p>{{ movie.overview || '暂缺剧情简介。' }}</p>
        <dl v-if="movie.directors.length || movie.cast_names.length">
          <template v-if="movie.directors.length"><dt>导演</dt><dd>{{ movie.directors.join('、') }}</dd></template>
          <template v-if="movie.cast_names.length"><dt>主演</dt><dd>{{ movie.cast_names.join('、') }}</dd></template>
        </dl>
      </section>

      <section class="film-related" :aria-labelledby="relatedTitleId">
        <h3 :id="relatedTitleId">推荐关联</h3>
        <p v-if="similar.data.value" class="muted">
          {{ similar.data.value.source === 'model' ? '按当前模型的电影嵌入相似度排列' : '按电影题材的重合度排列' }}
        </p>
        <div v-if="related.length" class="film-related__grid">
          <MovieCard v-for="item in related" :key="item.movie.movie_id" :movie="item.movie" />
        </div>
        <RequestState v-else :loading="similar.loading.value || !modelChoiceReady" :error="similar.error.value"
          empty="暂无相关电影。" @retry="similar.retry" />
      </section>
    </div>
  </article>
</template>
