<script setup lang="ts">
import { ElPagination } from 'element-plus'
import { CalendarClock, History, ListChecks } from 'lucide-vue-next'
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { accountContext, session, sessionApi } from '../api/session'
import type { InteractionEntry, Page, ViewEntry } from '../api/types'
import { formatDate } from '../catalog'
import PosterImage from '../components/PosterImage.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'

const route = useRoute()
const tab = ref<'views' | 'interactions'>('views')
const page = ref(1)
const pageSize = 12
watch(accountContext, () => { page.value = 1 })
const { data, loading, error, retry } = useRequest(
  () => [accountContext.value, tab.value, page.value],
  (signal) => accountContext.value
    ? sessionApi<Page<ViewEntry | InteractionEntry>>(`/me/history/${tab.value}`, { signal, params: { page: page.value, page_size: pageSize } })
    : Promise.resolve(null),
)

function setTab(value: 'views' | 'interactions') {
  page.value = 1
  tab.value = value
}
</script>

<template>
  <section class="content-page">
    <header class="page-heading">
      <span class="section-icon"><History :size="20" /></span>
      <h1>浏览历史</h1>
      <p v-if="session.me" class="muted">当前档案 · {{ session.me.persona?.display_name || session.me.user.display_name }}</p>
    </header>
    <RequestState v-if="session.restoring" loading />
    <RequestState v-else-if="!session.me" empty="登录或开启访客会话后，即可查看你的浏览和观影记录。">
      <RouterLink class="button-primary" :to="{ name: 'account', query: { next: route.fullPath } }">登录或访客体验</RouterLink>
    </RequestState>
    <template v-else>
      <div class="filter-pills history-tabs" aria-label="历史类型">
        <button type="button" class="filter-pill" :class="{ active: tab === 'views' }" :aria-pressed="tab === 'views'" @click="setTab('views')">
          <History :size="16" /> 浏览记录
        </button>
        <button type="button" class="filter-pill" :class="{ active: tab === 'interactions' }" :aria-pressed="tab === 'interactions'" @click="setTab('interactions')">
          <ListChecks :size="16" /> 观影与评分
        </button>
      </div>
      <RequestState v-if="!data?.items.length" :loading="loading" :error="error" :empty="tab === 'views' ? '还没有浏览记录。打开一部电影即可添加记录。' : '还没有观影或评分记录。'" @retry="retry">
        <RouterLink v-if="!loading && !error" class="button-subtle" :to="{ name: 'discover' }">发现电影</RouterLink>
      </RequestState>
      <template v-else>
        <ul class="history-list surface">
          <li v-for="item in data.items" :key="'view_id' in item ? item.view_id : item.movie.movie_id">
            <RouterLink :to="{ name: 'movie', params: { movieId: item.movie.movie_id } }" class="history-item">
              <PosterImage :title="item.movie.title" :src="item.movie.poster_url" :alternate="item.movie.alternate_poster_url" />
              <div class="history-title">
                <strong>{{ item.movie.title }}</strong>
                <span v-if="item.movie.original_title !== item.movie.title">{{ item.movie.original_title }}</span>
              </div>
              <div v-if="!('view_id' in item)" class="history-feedback">
                <span v-if="item.rating !== null">{{ item.rating.toFixed(1) }} 分</span>
                <span v-if="item.is_favorite">喜欢</span>
                <span v-if="item.is_disliked">不喜欢</span>
                <span v-if="item.watched_at">已看</span>
              </div>
              <time :datetime="'viewed_at' in item ? item.viewed_at : item.activity_at">
                <CalendarClock :size="15" />{{ formatDate('viewed_at' in item ? item.viewed_at : item.activity_at) }}
              </time>
            </RouterLink>
          </li>
        </ul>
        <div v-if="data.total > pageSize" class="pagination-wrap">
          <ElPagination v-model:current-page="page" layout="prev, pager, next" :pager-count="5" :page-size="pageSize" :total="data.total" />
        </div>
      </template>
    </template>
  </section>
</template>
