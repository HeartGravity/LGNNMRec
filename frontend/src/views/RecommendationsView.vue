<script setup lang="ts">
import { ElOption, ElSelect } from 'element-plus'
import { Activity, FlaskConical, Play, RefreshCw, Sparkles, Target, UserRound } from 'lucide-vue-next'
import { computed, defineAsyncComponent, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorMessage } from '../api/client'
import { activeModel, engineLabel, loadModels, modelChoice, modelChoiceReady, modelsError, modelsLoading, onlineModels, selectModel } from '../api/models'
import { preferenceRevision } from '../api/preferences'
import { accountContext, enterAsGuest, session, sessionApi } from '../api/session'
import type { Recommendation } from '../api/types'
import MovieCard from '../components/MovieCard.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import './recommendations.css'

const RecommendationOnboarding = defineAsyncComponent(() => import('../components/RecommendationOnboarding.vue'))
const route = useRoute()
const research = ref(false)
const guestBusy = ref(false)
const guestError = ref('')
const onboarding = computed(() => Boolean(session.me && !session.me.persona
  && session.me.user.account_type === 'registered' && !session.me.user.onboarding_completed))
const includeHits = computed(() => Boolean(session.me?.persona && research.value))
const scope = computed(() => `${accountContext.value}:${modelChoice.value}:${includeHits.value}:${onboarding.value}`)
const { data, loading, error, retry } = useRequest(
  () => [scope.value, modelChoiceReady.value, preferenceRevision.value, session.me?.user.preferred_genres.join(',')],
  signal => accountContext.value && modelChoiceReady.value && !onboarding.value
    ? sessionApi<Recommendation>('/me/recommendations', {
        signal, params: { top_k: 20, model_key: modelChoice.value || undefined, include_test_hits: includeHits.value || undefined },
      })
    : Promise.resolve(null),
  () => scope.value,
)
const strategies = {
  popular: { name: '题材与训练热度', text: '依据已选题材与 MovieLens 训练热度排序。' },
  cold_start_graph: { name: '偏好图推荐', text: '以你喜欢或高分评价的影片作为推荐起点。' },
  dataset: { name: 'Persona 模型推荐', text: '根据当前 MovieLens Persona 的训练图生成，并应用本会话的反馈。' },
}
const identity = computed(() => session.me?.persona?.display_name || session.me?.user.display_name)
const recommendationModel = computed(() => {
  const key = data.value?.model_key
  const model = key && onlineModels.value.find(entry => entry.model_key === key)
  return model ? engineLabel(model) : key || (activeModel.value && engineLabel(activeModel.value)) || ''
})
const comparison = computed(() => includeHits.value ? data.value?.test_evaluation : null)
const change = ref('')
const newcomerIds = ref(new Set<number>())
let last: { scope: string; ids: number[]; model: string | null; strategy: Recommendation['strategy'] } | null = null
watch(accountContext, () => { research.value = false }, { flush: 'sync' })
watch(scope, () => { change.value = ''; newcomerIds.value = new Set() })
watch(data, response => {
  if (!response) return
  const ids = response.items.map(item => item.movie.movie_id)
  const previous = last?.scope === scope.value && last.model === response.model_key && last.strategy === response.strategy ? last.ids : null
  last = { scope: scope.value, ids, model: response.model_key, strategy: response.strategy }
  if (!previous) return
  const additions = ids.filter(id => !previous.includes(id))
  const removed = previous.filter(id => !ids.includes(id))
  const rearranged = ids.filter((id, index) => previous.includes(id) && previous.indexOf(id) !== index)
  newcomerIds.value = new Set(additions)
  change.value = [
    additions.length ? `新增 ${additions.length} 部` : '',
    removed.length ? `移出 ${removed.length} 部` : '',
    rearranged.length ? `${rearranged.length} 部排名调整` : '',
  ].filter(Boolean).join(' · ') || '本次刷新，榜单顺序无变化。'
})

async function guest() {
  if (guestBusy.value) return
  guestBusy.value = true
  guestError.value = ''
  try {
    await enterAsGuest()
  } catch (cause) {
    guestError.value = errorMessage(cause, '暂时无法开启访客会话。')
  } finally {
    guestBusy.value = false
  }
}
</script>

<template>
  <section class="content-page recommendation-page">
    <header class="recommendation-heading">
      <div class="recommendation-heading__title">
        <span class="section-icon"><Sparkles :size="23" aria-hidden="true" /></span>
        <div><h1>每日推荐</h1><p v-if="identity" class="muted">{{ identity }} <span v-if="session.me?.persona?.persona_tag">· {{ session.me.persona.persona_tag }}</span></p></div>
      </div>
      <span v-if="data?.strategy && !onboarding" class="recommendation-strategy">{{ strategies[data.strategy].name }}</span>
    </header>

    <RequestState v-if="session.restoring" loading />
    <section v-else-if="!session.me" class="recommendation-signin surface" aria-labelledby="recommendation-signin-title">
      <h2 id="recommendation-signin-title">把喜欢的电影变成下一部推荐</h2>
      <p class="muted">登录保存偏好，或用访客身份探索。</p>
      <div class="recommendation-signin__actions">
        <RouterLink class="button-primary" :to="{ name: 'account', query: { next: route.fullPath } }"><UserRound :size="16" aria-hidden="true" /> 登录 / 注册</RouterLink>
        <button class="button-subtle" type="button" :disabled="guestBusy" @click="guest"><Play :size="16" aria-hidden="true" /> 以访客体验</button>
      </div>
      <p v-if="guestError" class="inline-error" role="alert">{{ guestError }}</p>
    </section>
    <RecommendationOnboarding v-else-if="onboarding" :key="accountContext" />
    <template v-else>
      <div class="recommendation-controls surface">
        <div class="recommendation-controls__engine">
          <label>推荐模型
            <ElSelect :model-value="modelChoice" :empty-values="[null, undefined]" :loading="modelsLoading"
              :disabled="modelsLoading || Boolean(modelsError)" aria-label="推荐模型" @update:model-value="selectModel">
              <ElOption value="" label="服务端默认模型" />
              <ElOption v-for="entry in onlineModels" :key="entry.model_key" :value="entry.model_key" :label="engineLabel(entry)" />
            </ElSelect>
          </label>
          <div v-if="data?.inference_ms != null" class="recommendation-runtime" title="后端模型排名耗时">
            <Activity :size="16" aria-hidden="true" /> <strong>{{ data.inference_ms.toFixed(2) }} ms</strong><small>本次推理</small>
          </div>
        </div>
        <div class="recommendation-controls__actions">
          <button v-if="session.me.persona" class="recommendation-research" type="button" role="switch"
            :aria-checked="research" @click="research = !research">
            <FlaskConical :size="16" aria-hidden="true" /><span>科研对照</span><span class="recommendation-research__track" aria-hidden="true"></span>
          </button>
          <button class="button-subtle" type="button" :disabled="loading || !modelChoiceReady" @click="retry"><RefreshCw :size="16" aria-hidden="true" /> 刷新推荐</button>
        </div>
        <p v-if="modelsError" class="inline-error recommendation-controls__error" role="alert">
          {{ modelsError }} <button type="button" class="text-button" @click="loadModels">重新加载</button>
        </p>
      </div>

      <div v-if="includeHits" class="recommendation-study" aria-live="polite">
        <Target :size="20" aria-hidden="true" />
        <div>
          <h2>Hit@20 · tstMat.pkl 训练选模对照</h2>
          <p v-if="comparison?.relevant_count">{{ comparison.hits }} 部命中 · {{ comparison.evaluated_items }} 部参与对照 · {{ comparison.relevant_count }} 条目标交互</p>
          <p v-else-if="comparison">当前 Persona 没有测试切分标签。</p>
          <p v-else-if="loading">正在为当前推荐名单匹配测试标签…</p>
        </div>
      </div>

      <div class="recommendation-results-head">
        <div><h2>Top 20 片单</h2><p v-if="data">{{ strategies[data.strategy].text }} <span v-if="data.model_key && recommendationModel">{{ recommendationModel }}。</span></p></div>
        <p class="recommendation-change" role="status">{{ loading && data ? '正在更新片单…' : change }}</p>
      </div>
      <p v-if="error && data" class="inline-error" role="alert">{{ error }} <button type="button" class="text-button" @click="retry">重试</button></p>
      <ol v-if="data?.items.length" class="movie-grid recommendation-grid" :aria-busy="loading">
        <li v-for="item in data.items" :key="item.movie.movie_id" class="recommendation-film" :class="{ 'recommendation-film--hit': includeHits && item.hit }">
          <MovieCard :movie="item.movie" :rank="item.rank" :eager="item.rank <= 6" />
          <div v-if="data.model_key || newcomerIds.has(item.movie.movie_id)" class="recommendation-film__metrics">
            <span v-if="includeHits && item.hit" class="recommendation-hit"><Target :size="13" aria-hidden="true" /> Hit@20</span>
            <span v-if="newcomerIds.has(item.movie.movie_id)" class="recommendation-new">本次新增</span>
            <span v-if="data.model_key" class="recommendation-score" title="模型原始排序分数">模型分 {{ item.score.toFixed(4) }}</span>
          </div>
        </li>
      </ol>
      <RequestState v-else grid :loading="loading || !modelChoiceReady" :error="error" empty="当前档案没有可推荐的电影。" @retry="retry" />
    </template>
  </section>
</template>
