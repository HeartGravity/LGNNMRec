<script setup lang="ts">
import { ElPagination } from 'element-plus'
import { gsap } from 'gsap'
import { CalendarClock, Eye, EyeOff, History, RotateCcw, Star, ThumbsDown, X } from 'lucide-vue-next'
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import type { ArchiveFacet, TimelineEntry, TimelineFilter } from '../api/archive'
import { errorMessage } from '../api/client'
import { changePreference, preferenceRevision } from '../api/preferences'
import { accountContext, session, sessionApi } from '../api/session'
import type { Page } from '../api/types'
import { secondaryMovieTitle } from '../catalog'
import { viewRevision } from '../composables/useMovieVisit'
import { useRequest } from '../composables/useRequest'
import { movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'
import RequestState from './RequestState.vue'

const route = useRoute()
const props = defineProps<{ facet: ArchiveFacet | null }>()
const emit = defineEmits<{ clearFacet: [] }>()
const selection = ref<TimelineFilter>('all')
const page = ref(1)
const pageSize = 12
const title = ref<HTMLElement>()
const glow = ref<HTMLElement>()
let highlight: gsap.core.Tween | undefined
const motion = window.matchMedia('(prefers-reduced-motion: no-preference)')
const notice = ref('')
const mutationError = ref('')
const pending = ref<number | null>(null)
const persona = computed(() => session.me?.persona)
const tabs = computed(() => [
  { key: 'all' as const, name: '全部', icon: History },
  { key: 'favorites' as const, name: '高分喜爱', icon: Star },
  { key: 'negative' as const, name: '负反馈', icon: ThumbsDown },
  { key: 'views' as const, name: '最近浏览', icon: Eye },
  ...(persona.value ? [{ key: 'hidden' as const, name: '已隐藏基准', icon: EyeOff }] : []),
])
const scope = computed(() => JSON.stringify([accountContext.value, selection.value, page.value, props.facet?.kind, props.facet?.value]))
const entries = useRequest(
  () => [scope.value, preferenceRevision.value, viewRevision.value],
  signal => accountContext.value
    ? sessionApi<Page<TimelineEntry>>('/me/history/timeline', {
        signal, params: { filter: selection.value, page: page.value, page_size: pageSize,
          ...(props.facet ? { [props.facet.kind]: props.facet.value } : {}) },
      })
    : Promise.resolve(null),
  () => scope.value,
)
const facetKind = { genre: '题材', decade: '年代', director: '导演', actor: '演员', month: '月份（UTC）', runtime: '片长' } as const
watch(() => props.facet, () => { page.value = 1 }, { flush: 'sync' })
watch(accountContext, () => {
  selection.value = 'all'
  page.value = 1
  pending.value = null
  notice.value = ''
  mutationError.value = ''
}, { flush: 'sync' })
watch(entries.data, result => {
  if (result && !result.items.length && page.value > 1) page.value = Math.max(1, Math.ceil(result.total / pageSize))
})

const date = new Intl.DateTimeFormat('zh-CN', { dateStyle: 'long', timeZone: 'Asia/Shanghai' })
const time = new Intl.DateTimeFormat('zh-CN', { timeStyle: 'short', timeZone: 'Asia/Shanghai' })
const number = new Intl.NumberFormat('zh-CN')
const groups = computed(() => {
  const days = new Map<string, TimelineEntry[]>()
  for (const entry of entries.data.value?.items ?? []) {
    const day = date.format(new Date(entry.event_at))
    if (!days.has(day)) days.set(day, [])
    days.get(day)?.push(entry)
  }
  return [...days].map(([day, items]) => ({ day, items }))
})
const empty = {
  all: '打开一部电影或记录反馈，即可开始生成足迹。',
  favorites: '暂无喜欢或评分至少 4 星的电影。',
  negative: '暂无不喜欢或评分不高于 2 星的电影。',
  views: '暂无浏览记录。',
  hidden: '当前 Persona 暂无隐藏的基准影片。',
}
const filterHint = computed(() => selection.value === 'favorites' ? '包含标记喜欢或至少 4 星的影片。' :
  selection.value === 'negative' ? '包含标记不喜欢，或未标记喜欢且不高于 2 星的影片。' : '')

function select(key: TimelineFilter) {
  page.value = 1
  selection.value = key
  mutationError.value = ''
  notice.value = ''
}
function goToPage(value: number) {
  page.value = value
  title.value?.focus({ preventScroll: true })
  title.value?.scrollIntoView({ block: 'start' })
}
function reveal() {
  title.value?.focus({ preventScroll: true })
  title.value?.scrollIntoView({ block: 'start', behavior: motion.matches ? 'smooth' : 'instant' })
  if (glow.value) {
    highlight?.kill()
    highlight = gsap.fromTo(glow.value, { opacity: .82 }, {
      opacity: 0, delay: motion.matches ? .28 : .75, duration: motion.matches ? .69 : 0,
    })
  }
}
defineExpose({ reveal })
onBeforeUnmount(() => highlight?.kill())

async function clearFacet() {
  emit('clearFacet')
  await nextTick()
  title.value?.focus({ preventScroll: true })
}
function dwellLabel(seconds: number) {
  const minutes = Math.floor(seconds / 60)
  return minutes ? `停留 ${minutes} 分 ${seconds % 60} 秒` : `停留 ${seconds} 秒`
}

async function manage(entry: TimelineEntry, action: 'restore' | 'clear') {
  if (pending.value !== null) return
  const context = accountContext.value
  pending.value = entry.movie.movie_id
  notice.value = ''
  mutationError.value = ''
  try {
    await changePreference(entry.movie.movie_id, () => action === 'restore'
      ? { is_hidden: false }
      : { rating: null, is_favorite: false, is_disliked: false, watched: false, is_hidden: false })
    if (accountContext.value !== context) return
    notice.value = action === 'restore' ? `《${entry.movie.title}》已恢复显示。` : `《${entry.movie.title}》已清除个人覆写。`
    title.value?.focus({ preventScroll: true })
  } catch (cause) {
    if (accountContext.value === context) mutationError.value = errorMessage(cause, '暂时无法保存修改，请重试。')
  } finally {
    if (accountContext.value === context) pending.value = null
  }
}
</script>

<template>
  <section id="archive-timeline" class="archive-timeline" aria-labelledby="archive-timeline-title">
    <header class="archive-section-header">
      <span ref="glow" class="archive-timeline__glow" aria-hidden="true"></span>
      <div><h2 id="archive-timeline-title" ref="title" tabindex="-1">完整观影与浏览足迹</h2>
        <p v-if="entries.data.value" class="muted">{{ number.format(entries.data.value.total) }} 条足迹 · 同日同片合并</p>
      </div>
    </header>
    <div class="archive-filters filter-pills" role="group" aria-label="筛选观影足迹">
      <button v-for="tab in tabs" :key="tab.key" type="button" class="filter-pill"
        :class="{ active: selection === tab.key }" :aria-pressed="selection === tab.key" @click="select(tab.key)">
        <component :is="tab.icon" :size="16" aria-hidden="true" /> {{ tab.name }}
      </button>
    </div>
    <div v-if="facet" class="archive-facet" role="group" aria-label="图表联动筛选">
      <span role="status">{{ facetKind[facet.kind] }} · <strong>{{ facet.label }}</strong></span>
      <button type="button" @click="clearFacet"><X :size="15" aria-hidden="true" /> 清除筛选</button>
    </div>
    <p v-if="filterHint" class="archive-filter-hint muted">{{ filterHint }}</p>
    <p v-if="notice" class="inline-success" role="status">{{ notice }}</p>
    <p v-if="mutationError" class="inline-error" role="alert">{{ mutationError }}</p>

    <RequestState v-if="!groups.length || entries.error.value" :loading="entries.loading.value" :error="entries.error.value"
      :empty="facet ? '当前条件下暂无足迹，可以清除图表筛选查看其他记录。' : empty[selection]" @retry="entries.retry">
      <RouterLink v-if="!facet && selection === 'all' && !entries.loading.value && !entries.error.value"
        class="button-subtle" :to="{ name: 'catalog' }">浏览电影库</RouterLink>
    </RequestState>
    <div v-else class="archive-timeline__groups" :aria-busy="entries.loading.value">
      <section v-for="group in groups" :key="group.day" class="archive-day" :aria-label="group.day">
        <h3><CalendarClock :size="16" aria-hidden="true" /> {{ group.day }}</h3>
        <ol class="archive-day__items surface">
          <li v-for="entry in group.items" :key="entry.movie.movie_id">
            <RouterLink :to="movieLocation(route, entry.movie.movie_id)" class="archive-entry__movie">
              <PosterImage :title="entry.movie.title" :src="entry.movie.poster_url" :alternate="entry.movie.alternate_poster_url" size="w185" />
              <span><strong>{{ entry.movie.title }}</strong><small v-if="secondaryMovieTitle(entry.movie)">{{ secondaryMovieTitle(entry.movie) }}</small></span>
            </RouterLink>
            <div class="archive-entry__badges">
              <span v-if="entry.rating != null" class="archive-entry__rating"><Star :size="13" aria-hidden="true" /> {{ entry.rating.toFixed(1) }} / 5</span>
              <span v-if="entry.is_favorite">喜欢</span><span v-if="entry.is_disliked">不喜欢</span>
              <span v-if="entry.watched_at">已看</span>
              <span v-if="entry.is_hidden">已隐藏基准</span>
              <span v-if="persona && entry.has_override" class="archive-entry__override">{{ entry.override_rating == null ? 'Persona 覆写' : '评分已覆写' }}</span>
              <span v-if="entry.view_count || entry.kind === 'view'" class="archive-entry__view">
                浏览 {{ entry.view_count || 1 }} 次<span v-if="entry.dwell_seconds"> · {{ dwellLabel(entry.dwell_seconds) }}</span>
              </span>
            </div>
            <time :datetime="entry.event_at">{{ time.format(new Date(entry.event_at)) }}</time>
            <div v-if="persona && entry.has_override" class="archive-entry__actions">
              <button v-if="entry.is_hidden" type="button" :disabled="pending !== null" @click="manage(entry, 'restore')">
                <Eye :size="14" aria-hidden="true" /> 恢复显示
              </button>
              <button type="button" :disabled="pending !== null" @click="manage(entry, 'clear')">
                <RotateCcw :size="14" aria-hidden="true" /> 清除覆写
              </button>
            </div>
          </li>
        </ol>
      </section>
    </div>

    <div v-if="(entries.data.value?.total ?? 0) > pageSize && entries.data.value?.items.length" class="pagination-wrap">
      <ElPagination :current-page="page" layout="prev, pager, next" :pager-count="5" :page-size="pageSize"
        :total="entries.data.value.total" @update:current-page="goToPage" />
    </div>
  </section>
</template>
