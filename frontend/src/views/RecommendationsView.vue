<script setup lang="ts">
import { ElButton, ElOption, ElSelect } from 'element-plus'
import { RefreshCw, Sparkles } from 'lucide-vue-next'
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import { accountContext, session, sessionApi } from '../api/session'
import type { ModelSummary, Recommendation } from '../api/types'
import MovieCard from '../components/MovieCard.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'

const route = useRoute()
const model = ref('default')
const models = useRequest(() => Boolean(accountContext.value), (signal) => (
  accountContext.value ? api<ModelSummary[]>('/models', { signal }) : Promise.resolve([])
))
const { data, loading, error, retry } = useRequest(
  () => [accountContext.value, model.value, session.me?.user.preferred_genres.join(',')],
  (signal) => accountContext.value
    ? sessionApi<Recommendation>('/me/recommendations', {
      signal, params: { top_k: 20, model_key: model.value === 'default' ? undefined : model.value },
    })
    : Promise.resolve(null),
)
const strategy = { popular: '按题材与训练热度推荐', cold_start_graph: '根据你的观影偏好推荐', dataset: '根据当前体验档案推荐' }
</script>

<template>
  <section class="content-page">
    <header class="page-heading">
      <span class="section-icon"><Sparkles :size="20" /></span>
      <h1>为你推荐</h1>
      <p v-if="data" class="muted">{{ strategy[data.strategy] }}</p>
    </header>
    <RequestState v-if="session.restoring" loading />
    <RequestState v-else-if="!session.me" empty="登录或开启访客会话，查看当前档案的电影推荐。">
      <RouterLink class="button-primary" :to="{ name: 'account', query: { next: route.fullPath } }">登录或访客体验</RouterLink>
    </RequestState>
    <template v-else>
      <div class="recommendation-toolbar">
        <span>{{ session.me.persona?.display_name || session.me.user.display_name }}</span>
        <ElSelect v-model="model" aria-label="推荐模型">
          <ElOption value="default" label="默认推荐模型" />
          <ElOption v-for="entry in models.data.value?.filter((item) => item.is_online_enabled)" :key="entry.model_key"
            :value="entry.model_key" :label="entry.display_name" />
        </ElSelect>
        <ElButton :disabled="loading" @click="retry"><RefreshCw :size="15" /> 刷新推荐</ElButton>
      </div>
      <div v-if="data?.items.length" class="movie-grid">
        <MovieCard v-for="item in data.items" :key="item.movie.movie_id" :movie="item.movie" :rank="item.rank" />
      </div>
      <RequestState v-else grid :loading="loading" :error="error" empty="当前档案没有可推荐的电影。" @retry="retry" />
    </template>
  </section>
</template>
