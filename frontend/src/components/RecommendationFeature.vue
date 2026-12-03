<script setup lang="ts">
import { Heart, Info, Shuffle, Target } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorMessage } from '../api/client'
import { eras, runtimes, type DailyMovie, type Mood } from '../api/daily'
import { changePreference } from '../api/preferences'
import { accountContext } from '../api/session'
import { backdropUrl, genreLabel, secondaryMovieTitle } from '../catalog'
import { movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'

const props = defineProps<{ item: DailyMovie; mood: Mood; model: boolean; showHits: boolean; canRotate: boolean }>()
defineEmits<{ rotate: [] }>()
const route = useRoute()
const artFailed = ref(false)
const pending = ref(false)
const message = ref('')
const failed = ref(false)
const movie = computed(() => props.item.movie)
const image = computed(() => artFailed.value ? undefined : backdropUrl(movie.value.backdrop_path))
const secondary = computed(() => secondaryMovieTitle(movie.value))
const conditions = computed(() => [
  props.item.matched_genres.map(genreLabel).join(' / '),
  props.item.matched_era ? eras.find(option => option.value === props.mood.era)?.chip : '',
  props.item.matched_runtime ? runtimes.find(option => option.value === props.mood.runtime)?.chip : '',
].filter(Boolean))
const constraintCount = computed(() => Number(props.mood.genres.length > 0) + Number(props.mood.era !== 'any') + Number(props.mood.runtime !== 'any'))
const match = computed(() => props.item.baseline_fill
  ? (props.model ? '符合你的长期偏好' : '精选补位')
  : constraintCount.value ? `契合 ${conditions.value.length} / ${constraintCount.value} 项偏好` : props.model ? '个性推荐' : '口碑精选')
const reason = computed(() => {
  const related = props.item.related
  const intent = conditions.value.length ? `契合你今天想看的「${conditions.value.join(' · ')}」。` : ''
  const relationship = related ? `与${related.source === 'anchor' ? '你本次选中的' : '你有过正向互动的'}《${related.title}》在模型的电影向量空间中相近。` : ''
  return intent + relationship || (props.model ? '根据你的观影历史和模型排序推荐。' : '参考 MovieLens 口碑与今天的偏好推荐。')
})
watch(() => movie.value.movie_id, () => { artFailed.value = false; message.value = ''; pending.value = false; failed.value = false })

async function favorite() {
  if (pending.value) return
  const context = accountContext.value
  const id = movie.value.movie_id
  pending.value = true
  failed.value = false
  message.value = ''
  try {
    const saved = await changePreference(id, value => ({ is_favorite: !value.is_favorite, is_disliked: false, is_hidden: false }))
    if (context === accountContext.value && id === movie.value.movie_id) message.value = saved.is_favorite ? '已收藏' : '已取消收藏'
  } catch (cause) {
    if (context === accountContext.value && id === movie.value.movie_id) {
      failed.value = true
      message.value = errorMessage(cause, '收藏失败，请重试。')
    }
  } finally {
    if (context === accountContext.value && id === movie.value.movie_id) pending.value = false
  }
}
</script>

<template>
  <article class="daily-feature" :class="{ 'daily-feature--poster-only': !image }" aria-label="今日头号推荐">
    <img v-if="image" class="daily-feature__image" :src="image" alt="" width="1280" height="720" decoding="async" @error="artFailed = true" />
    <div class="daily-feature__shade" aria-hidden="true"></div>
    <div class="daily-feature__content">
      <div class="daily-feature__poster" aria-hidden="true"><PosterImage :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url" size="w185" eager /></div>
      <div class="daily-feature__copy">
        <p class="daily-feature__kicker">今日头号推荐</p>
        <h2>{{ movie.title }}</h2><p v-if="secondary" class="daily-feature__original">{{ secondary }}</p>
        <div class="daily-feature__badges">
          <span>{{ match }}</span><span v-if="showHits && item.hit" class="recommendation-hit"><Target :size="13" /> Hit@20</span>
        </div>
        <p class="daily-feature__reason">{{ reason }}</p>
        <div class="daily-feature__actions">
          <RouterLink class="button-primary" :to="movieLocation(route, movie.movie_id)"><Info :size="16" /> 查看详情</RouterLink>
          <button type="button" class="button-subtle" :disabled="pending" @click="favorite"><Heart :size="16" /> 收藏</button>
          <button type="button" class="button-subtle" :disabled="!canRotate" @click="$emit('rotate')"><Shuffle :size="16" /> 换一部头号推荐</button>
        </div>
        <p v-if="message" :class="failed ? 'inline-error' : 'film-card__message'" :role="failed ? 'alert' : 'status'">{{ message }}</p>
      </div>
    </div>
  </article>
</template>
