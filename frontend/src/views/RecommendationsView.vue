<script setup lang="ts">
import { ElOption, ElSelect } from 'element-plus'
import { Activity, Play, SlidersHorizontal, Target, UserRound, X } from 'lucide-vue-next'
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorMessage } from '../api/client'
import { defaultSelection, eras, moodOf, runtimes, type DailyResult, type DailySelection, type TuningPreview } from '../api/daily'
import { engineLabel, loadModels, modelChoice, modelChoiceReady, modelsError, modelsLoading, onlineModels, selectModel } from '../api/models'
import { changePreference, preferenceRevision } from '../api/preferences'
import { accountContext, enterAsGuest, saveOnboarding, session, sessionApi } from '../api/session'
import MovieCard from '../components/MovieCard.vue'
import RecommendationFeature from '../components/RecommendationFeature.vue'
import RecommendationOnboarding from '../components/RecommendationOnboarding.vue'
import RequestState from '../components/RequestState.vue'
import { genreLabel } from '../catalog'
import { useRequest } from '../composables/useRequest'
import './recommendations.css'

const route = useRoute()
const research = ref(false)
const mixerOpen = ref(false)
const mixerExpanded = ref(false)
const mixerError = ref('')
const metricsDialog = ref<HTMLDialogElement>()
const metricsUnread = ref(false)
const onboardingClosed = ref(false)
const guestBusy = ref(false)
const saving = ref(false)
const generating = ref(false)
const feedback = ref('')
const actionError = ref('')
const selection = ref(defaultSelection())
const resultMood = ref(moodOf(selection.value))
const heroId = ref<number | null>(null)
const pendingRemovals = ref(new Set<number>())
const contextInfo = useRequest(() => accountContext.value, signal => accountContext.value
  ? sessionApi<TuningPreview>('/me/recommendations/tuning', { signal }) : Promise.resolve(null))
const firstVisit = computed(() => Boolean(session.me && !session.me.persona && !session.me.user.onboarding_completed
  && contextInfo.data.value?.interaction_count === 0 && !onboardingClosed.value))
const includeHits = computed(() => Boolean(session.me?.persona && research.value))
const mood = computed(() => moodOf(selection.value))
const ready = computed(() => Boolean(accountContext.value && !contextInfo.loading.value && !firstVisit.value && modelChoiceReady.value))
let animationEnd = 0

const { data, loading, error, retry } = useRequest(
  () => [accountContext.value, ready.value, selection.value, preferenceRevision.value, modelChoice.value, includeHits.value,
    session.me?.user.preferred_genres.join(',')],
  async signal => {
    if (!ready.value) return null
    const request = sessionApi<DailyResult>('/me/recommendations', {
      method: 'POST', signal, body: {
        ...mood.value, anchor_movie_ids: selection.value.anchors.map(movie => movie.movie_id),
        model_key: modelChoice.value || undefined, include_test_hits: includeHits.value,
      },
    })
    const remaining = animationEnd - performance.now()
    if (remaining <= 0) return request
    const [result] = await Promise.all([request, new Promise(resolve => window.setTimeout(resolve, remaining))])
    return result
  },
  () => accountContext.value,
)

const identity = computed(() => session.me?.persona?.display_name || session.me?.user.display_name)
const displayed = computed(() => {
  const items = data.value?.items.filter(item => !pendingRemovals.value.has(item.movie.movie_id)) ?? []
  const reserve = data.value?.reserve
  if (items.length < 20 && reserve && !pendingRemovals.value.has(reserve.movie.movie_id)) items.push(reserve)
  return items
})
const featured = computed(() => displayed.value.find(item => item.movie.movie_id === heroId.value) ?? displayed.value[0])
const others = computed(() => displayed.value.filter(item => item.movie.movie_id !== featured.value?.movie.movie_id))
const model = computed(() => onlineModels.value.find(entry => entry.model_key === data.value?.model_key))
const modelName = computed(() => model.value
  ? (model.value.stage === 'teacher' ? `Teacher ${model.value.gnn_layer}L` : engineLabel(model.value))
  : data.value?.model_key || 'MovieLens 精选')
const comparison = computed(() => includeHits.value ? data.value?.test_evaluation : null)
const eraLabel = computed(() => eras.find(era => era.value === mood.value.era)?.chip)
const runtimeLabel = computed(() => runtimes.find(runtime => runtime.value === mood.value.runtime)?.chip)
const listTitle = computed(() => {
  if (!data.value) return ''
  const hour = Number(new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hourCycle: 'h23', timeZone: 'Asia/Shanghai' }).format(new Date()))
  const period = hour < 5 || hour >= 18 ? '夜晚' : hour < 11 ? '清晨' : '午间'
  return `属于你的${period}片单`
})
const storageKey = computed(() => {
  if (!session.me) return ''
  const day = new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeZone: 'Asia/Shanghai' }).format(new Date())
  return `lightgnn-daily-${session.me.user.app_user_id}-${session.me.persona?.app_user_id ?? 'self'}-${day}`
})

function restoreSelection() {
  if (!storageKey.value) return defaultSelection()
  try {
    const cached = sessionStorage.getItem(storageKey.value)
    if (cached) return JSON.parse(cached) as DailySelection
  } catch {
    return defaultSelection()
  }
  return defaultSelection()
}
function storeSelection(value: DailySelection) {
  selection.value = value
  try {
    if (storageKey.value) sessionStorage.setItem(storageKey.value, JSON.stringify(value))
  } catch {
    // This session can still tune recommendations when storage is unavailable.
  }
}

const change = ref('')
const newcomerIds = ref(new Set<number>())
let previous: DailyResult | null = null
function metricsWereRead(result: DailyResult) {
  try {
    return sessionStorage.getItem(`${storageKey.value}-reviewed-model`) === JSON.stringify(result.model_key)
  } catch {
    return false
  }
}
function markMetricsRead(result: DailyResult) {
  metricsUnread.value = false
  try {
    sessionStorage.setItem(`${storageKey.value}-reviewed-model`, JSON.stringify(result.model_key))
  } catch {
    // The badge can still be cleared on this page.
  }
}
function openMetrics() {
  if (!data.value || !metricsDialog.value) return
  metricsDialog.value.showModal()
  markMetricsRead(data.value)
}
function closeMetrics() {
  metricsDialog.value?.close()
}
onBeforeUnmount(closeMetrics)

watch(accountContext, () => {
  selection.value = restoreSelection()
  resultMood.value = moodOf(selection.value)
  onboardingClosed.value = Boolean(selection.value.anchors.length)
  research.value = false
  mixerOpen.value = false
  mixerExpanded.value = false
  mixerError.value = ''
  closeMetrics()
  metricsUnread.value = false
  saving.value = false
  generating.value = false
  animationEnd = 0
  actionError.value = ''
  feedback.value = ''
  change.value = ''
  heroId.value = null
  pendingRemovals.value = new Set()
  newcomerIds.value = new Set()
  previous = null
}, { immediate: true, flush: 'sync' })
watch(firstVisit, active => { if (active) mixerOpen.value = true })
watch(loading, active => { if (!active) generating.value = false })
watch(data, result => {
  if (!result) return
  const switched = previous !== null && result.model_key !== previous.model_key
  if (metricsDialog.value?.open) markMetricsRead(result)
  else if (!previous || switched) metricsUnread.value = switched || !metricsWereRead(result)
  resultMood.value = moodOf(selection.value)
  heroId.value = null
  const ids = result.items.map(item => item.movie.movie_id)
  for (const id of pendingRemovals.value) if (!ids.includes(id)) pendingRemovals.value.delete(id)
  if (previous) {
    const oldIds = previous.items.map(item => item.movie.movie_id)
    const added = ids.filter(id => !oldIds.includes(id))
    const removed = oldIds.filter(id => !ids.includes(id)).length
    const moved = ids.filter((id, position) => oldIds.includes(id) && oldIds.indexOf(id) !== position).length
    newcomerIds.value = new Set(added)
    const latencies = switched && previous.inference_ms != null && result.inference_ms != null
      ? `${previous.inference_ms.toFixed(2)} → ${result.inference_ms.toFixed(2)} ms` : ''
    change.value = [switched ? '模型已切换' : '', added.length ? `新增 ${added.length} 部` : '', removed ? `移出 ${removed} 部` : '',
      moved ? `${moved} 部排名调整` : '', latencies].filter(Boolean).join(' · ') || '榜单顺序无变化'
  }
  previous = result
})

async function guest() {
  if (guestBusy.value) return
  guestBusy.value = true
  actionError.value = ''
  try { await enterAsGuest() }
  catch (cause) { actionError.value = errorMessage(cause, '暂时无法开启访客会话。') }
  finally { guestBusy.value = false }
}

async function apply(value?: DailySelection) {
  if (saving.value) return
  const context = accountContext.value
  saving.value = true
  mixerError.value = ''
  try {
    if (firstVisit.value && session.me) {
      await saveOnboarding(value?.genres ?? session.me.user.preferred_genres, value?.anchors.map(movie => movie.movie_id))
    }
    if (context !== accountContext.value) return
    if (value) {
      animationEnd = performance.now() + (matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 600)
      generating.value = true
    }
    storeSelection(value ? { ...value, genres: [...value.genres], anchors: [...value.anchors] } : defaultSelection())
    onboardingClosed.value = true
    closeMixer()
  } catch (cause) {
    if (context === accountContext.value) mixerError.value = errorMessage(cause, '暂时无法应用偏好，请重试。')
  } finally {
    if (context === accountContext.value) saving.value = false
  }
}

function removeChip(patch: Partial<DailySelection>) {
  storeSelection({ ...selection.value, ...patch })
}
function removeGenre(genre: string) {
  removeChip({ genres: mood.value.genres.filter(value => value !== genre), manualGenres: selection.value.manualGenres?.filter(value => value !== genre) })
}
function activateMixer() {
  if (!mixerExpanded.value) {
    mixerExpanded.value = true
    return
  }
  mixerError.value = ''
  mixerOpen.value = true
}
function closeMixer() {
  mixerOpen.value = false
  mixerExpanded.value = false
}
function rotate() {
  const next = displayed.value.findIndex(item => item.movie.movie_id === featured.value?.movie.movie_id) + 1
  heroId.value = displayed.value[next % displayed.value.length]?.movie.movie_id ?? null
}
async function dismiss(movieId: number) {
  if (pendingRemovals.value.has(movieId)) return
  const context = accountContext.value
  feedback.value = ''
  actionError.value = ''
  pendingRemovals.value.add(movieId)
  try {
    await changePreference(movieId, () => ({ is_disliked: true, is_favorite: false }))
    if (context === accountContext.value) feedback.value = '已记录不感兴趣，片单已补位。'
  } catch (cause) {
    if (context === accountContext.value) {
      pendingRemovals.value.delete(movieId)
      actionError.value = errorMessage(cause, '反馈暂时无法保存，请重试。')
    }
  }
}
</script>

<template>
  <section class="content-page recommendation-page">
    <header class="recommendation-heading">
      <div><h1>每日推荐</h1><p v-if="identity" class="muted">{{ identity }} <span v-if="session.me?.persona?.persona_tag">· {{ session.me.persona.persona_tag }}</span></p></div>
      <div v-if="session.me && !contextInfo.loading.value" class="recommendation-controls">
        <label v-if="!firstVisit">推理模型
          <ElSelect :model-value="modelChoice" :empty-values="[null, undefined]" :loading="modelsLoading"
            :disabled="modelsLoading || Boolean(modelsError)" aria-label="推荐模型" @update:model-value="selectModel">
            <ElOption value="" label="自动 · 默认模型" />
            <ElOption v-for="entry in onlineModels" :key="entry.model_key" :value="entry.model_key"
              :label="entry.stage === 'teacher' ? `Teacher ${entry.gnn_layer}L` : engineLabel(entry)" />
          </ElSelect>
        </label>
        <button v-if="session.me.persona" class="recommendation-research" type="button" role="switch" :aria-checked="research" @click="research = !research">
          <Target :size="16" aria-hidden="true" /> 显示 Hit@20 命中标记
        </button>
        <button class="daily-icon-button daily-mixer" type="button" :class="{ 'daily-mixer--expanded': mixerExpanded }"
          :aria-label="mixerExpanded ? '想换个口味？' : '展开观影偏好入口'" :aria-haspopup="mixerExpanded ? 'dialog' : undefined"
          :aria-expanded="mixerExpanded" aria-controls="daily-mixer-label" :title="mixerExpanded ? undefined : '观影偏好'" @click="activateMixer">
          <SlidersHorizontal :size="18" aria-hidden="true" /><span id="daily-mixer-label" class="daily-mixer__label" :aria-hidden="!mixerExpanded">想换个口味？</span>
        </button>
      </div>
    </header>

    <RequestState v-if="session.restoring" loading />
    <section v-else-if="!session.me" class="recommendation-signin surface" aria-labelledby="recommendation-signin-title">
      <h2 id="recommendation-signin-title">今晚，从一部电影开始</h2>
      <div class="recommendation-signin__actions">
        <RouterLink class="button-primary" :to="{ name: 'account', query: { next: route.fullPath } }"><UserRound :size="16" /> 登录 / 注册</RouterLink>
        <button class="button-subtle" type="button" :disabled="guestBusy" @click="guest"><Play :size="16" /> 以访客体验</button>
      </div>
    </section>
    <RequestState v-else-if="contextInfo.loading.value" loading />
    <template v-else>
      <RecommendationOnboarding v-if="mixerOpen" :key="accountContext" :first-visit="firstVisit"
        :initial="selection" :busy="saving" :error="mixerError" @apply="apply" @skip="apply()" @close="closeMixer" />
      <p v-if="modelsError" class="inline-error" role="alert">{{ modelsError }} <button type="button" class="text-button" @click="loadModels">重新加载</button></p>

      <template v-if="!firstVisit">
        <div v-if="generating" class="daily-inference" role="status">
          <div><Activity :size="16" aria-hidden="true" /> 生成今日片单 · 正在计算候选与重排</div>
          <div class="daily-inference__skeleton" aria-hidden="true"></div>
        </div>
        <template v-else>
          <div v-if="data" class="daily-results-heading">
            <div class="daily-results-heading__title">
              <h2>{{ listTitle }}</h2>
              <button class="daily-icon-button daily-metrics-button" type="button" aria-haspopup="dialog"
                :aria-label="metricsUnread ? '推荐测评，有新结果' : '推荐测评'" title="查看推荐测评" @click="openMetrics">
                <Activity :size="18" aria-hidden="true" /><span v-if="metricsUnread" class="daily-metrics-button__dot" aria-hidden="true"></span>
              </button>
            </div>
            <div v-if="mood.genres.length || eraLabel || runtimeLabel || mood.exploration !== 50" class="daily-chips" aria-label="当前偏好">
              <button v-for="genre in mood.genres" :key="genre" type="button" :aria-label="`移除${genreLabel(genre)}`"
                @click="removeGenre(genre)">{{ genreLabel(genre) }} <X :size="13" /></button>
              <button v-if="eraLabel" type="button" aria-label="移除年代偏好" @click="removeChip({ era: 'any' })">{{ eraLabel }} <X :size="13" /></button>
              <button v-if="runtimeLabel" type="button" aria-label="移除片长偏好" @click="removeChip({ runtime: 'any' })">{{ runtimeLabel }} <X :size="13" /></button>
              <button v-if="mood.exploration !== 50" type="button" aria-label="重置冷门探索度" @click="removeChip({ exploration: 50 })">探索 {{ mood.exploration }}% <X :size="13" /></button>
            </div>
            <p v-if="feedback || loading" class="recommendation-change" role="status">{{ loading ? '正在更新片单…' : feedback }}</p>
          </div>
          <p v-if="error && data" class="inline-error" role="alert">{{ error }} <button type="button" class="text-button" @click="retry">重试</button></p>
          <RecommendationFeature v-if="featured" :item="featured" :mood="resultMood" :model="Boolean(data?.model_key)" :show-hits="includeHits"
            :can-rotate="displayed.length > 1" @rotate="rotate" />
          <div v-if="others.length" class="recommendation-results-head"><h2>继续探索</h2><span>Top 2–{{ displayed.length }}</span></div>
          <TransitionGroup v-if="others.length" tag="ol" name="daily-list" class="movie-grid recommendation-grid" :aria-busy="loading">
            <li v-for="(item, position) in others" :key="item.movie.movie_id" class="recommendation-film" :class="{ 'recommendation-film--hit': includeHits && item.hit }">
              <MovieCard :movie="item.movie" :rank="position + 2" :eager="position < 4" curated dismissible @dismiss="dismiss(item.movie.movie_id)" />
              <div class="recommendation-film__metrics">
                <span v-if="includeHits && item.hit" class="recommendation-hit"><Target :size="13" /> Hit@20</span>
                <span v-if="item.baseline_fill" class="recommendation-fallback">{{ data?.model_key ? '符合你的长期偏好' : '精选补位' }}</span>
                <span v-else-if="newcomerIds.has(item.movie.movie_id)" class="recommendation-new">本次新增</span>
              </div>
            </li>
          </TransitionGroup>
          <RequestState v-if="!featured" grid :loading="loading || !modelChoiceReady" :error="error" empty="当前可推荐电影已浏览完毕。" @retry="retry" />
        </template>
      </template>
      <dialog v-if="data && !firstVisit" ref="metricsDialog" class="daily-dialog daily-dialog--metrics"
        aria-labelledby="daily-metrics-title" @cancel.prevent="closeMetrics" @click.self="closeMetrics">
        <div class="daily-metrics">
          <header>
            <div><h2 id="daily-metrics-title">推荐测评</h2><p>{{ modelName }}</p></div>
            <button class="daily-icon-button daily-dialog__close" type="button" aria-label="关闭推荐测评" autofocus @click="closeMetrics"><X :size="18" aria-hidden="true" /></button>
          </header>
          <dl class="daily-metrics__values">
            <div v-if="data.inference_ms != null"><dt>模型排序</dt><dd>{{ data.inference_ms.toFixed(2) }} ms</dd></div>
            <div><dt>偏好重排</dt><dd>{{ data.rerank_ms.toFixed(2) }} ms</dd></div>
            <div><dt>参与重排的候选</dt><dd>{{ data.candidate_count.toLocaleString('zh-CN') }} 部</dd></div>
            <div v-if="model?.disk_fp16_mb != null"><dt>模型文件大小</dt><dd>{{ model.disk_fp16_mb.toFixed(1) }} MiB</dd></div>
            <div v-if="model && data.strategy === 'cold_start_graph'"><dt>邻域向量</dt><dd>{{ model.gnn_layer }} 层</dd></div>
          </dl>
          <p v-if="data.inference_ms != null" class="daily-metrics__note">模型先为影片排序，再结合你的偏好调整候选顺序。</p>
          <p v-else class="daily-metrics__note">本次从精选影片中筛选候选，再结合你的偏好调整顺序。</p>
          <p v-if="change" class="daily-metrics__change">{{ change }}</p>
          <div v-if="comparison" class="daily-metrics__study">
            <h3><Target :size="16" aria-hidden="true" /> Hit@{{ comparison.cutoff }}</h3>
            <p>{{ comparison.hits }} 部命中 / {{ comparison.evaluated_items }} 部参与对照 · {{ comparison.relevant_count }} 条测试交互</p>
          </div>
        </div>
      </dialog>
    </template>
    <p v-if="actionError" class="inline-error daily-action-error" role="alert">{{ actionError }}</p>
  </section>
</template>
