<script setup lang="ts">
import { Aperture, Check, Crown, FlaskConical, Gauge, HardDrive, ScanFace, Sparkles, UsersRound } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { api, errorMessage } from '../api/client'
import { enterPersona, session } from '../api/session'
import type { Movie, Page, PersonaPreview } from '../api/types'
import FilmRail from '../components/FilmRail.vue'
import HomeSpotlight from '../components/HomeSpotlight.vue'
import RequestState from '../components/RequestState.vue'
import TrendingCarousel from '../components/TrendingCarousel.vue'
import { useRequest } from '../composables/useRequest'
import type { EvaluationDashboard } from '../lab/types'
import { labUrl } from '../router'
import './home.css'

const { data: trending, loading: trendingLoading, error: trendingError, retry: retryTrending } = useRequest(
  () => 'trending', signal => api<Movie[]>('/movies/trending', { signal, params: { limit: 20 } }),
)
const posterCatalog = useRequest(() => 'home-posters', signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'rating', has_poster: true, page_size: 80 },
}))
const topFilms = computed(() => (trending.value ?? []).slice(0, 10))
const wallFilms = computed(() => {
  if (trendingLoading.value || posterCatalog.loading.value) return []
  const mostRated = trending.value ?? []
  const rankedIds = new Set(mostRated.map(movie => movie.movie_id))
  const extra = (posterCatalog.data.value?.items ?? []).filter(movie => !rankedIds.has(movie.movie_id))
    .sort((left, right) => right.ml_rating_count - left.ml_rating_count || left.movie_id - right.movie_id)
  return [...mostRated, ...extra]
})

const { data: personas, loading: personasLoading, error: personasError, retry: retryPersonas } = useRequest(
  () => 'personas', signal => api<PersonaPreview[]>('/personas', { signal }),
)
const personaBusy = ref<number | null>(null)
const personaError = ref('')
const personasOnHome = computed(() => (personas.value ?? []).slice(0, 4))
async function tryPersona(persona: PersonaPreview) {
  if (personaBusy.value !== null || session.restoring) return
  personaBusy.value = persona.app_user_id
  personaError.value = ''
  try {
    await enterPersona(persona.app_user_id)
  } catch (cause) {
    personaError.value = errorMessage(cause, '暂时无法切换影迷档案。')
  } finally {
    personaBusy.value = null
  }
}
const dates = new Intl.DateTimeFormat('en', { year: 'numeric', timeZone: 'Asia/Shanghai' })
function years(history: PersonaPreview['history_summary']) {
  if (!history.first_rated_at || !history.last_rated_at) return ''
  const first = dates.format(new Date(history.first_rated_at))
  const last = dates.format(new Date(history.last_rated_at))
  return first === last ? `${first} 年` : `${first}–${last}`
}

const gems = useRequest(() => 'gems', signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'hidden_gems', page_size: 12, has_poster: true },
}))
const shortFilms = useRequest(() => 'short', signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'rating', page_size: 12, max_runtime: 100, has_poster: true },
}))
const decades = [{ year: 1980, name: '80s' }, { year: 1990, name: '90s' }, { year: 2000, name: '2000s' }, { year: 2010, name: '2010s' }]
const decade = ref(1990)
const classics = useRequest(() => decade.value, signal => api<Page<Movie>>('/movies', {
  signal, params: { sort: 'rating', page_size: 12, year_min: decade.value, year_max: decade.value + 9, has_poster: true },
}))

const { data: evaluation, loading: metricsLoading, error: metricsError, retry: retryMetrics } = useRequest(
  () => 'engine-metrics', signal => api<EvaluationDashboard>('/evaluation/models', { signal, params: { split: 'valid' } }),
)
const enginePair = computed(() => {
  const report = evaluation.value
  if (!report) return null
  const teacher = report.models.find(entry => entry.model.model_key === report.teacher_model_key)
  const student = report.models.find(entry => entry.model.is_default && entry.model.stage === 'student')
  return teacher && student ? { report, teacher, student } : null
})
const engineDescription = computed(() => {
  const pair = enginePair.value
  return pair ? `${pair.teacher.model.gnn_layer} 层 Teacher 与默认 ${pair.student.model.gnn_layer} 层 LightGNN 的实测对比` : '默认学生模型与 Teacher 的测评'
})
const metrics = computed(() => {
  if (!enginePair.value) return []
  const { report, teacher, student } = enginePair.value
  const baselineRecall = teacher.offline?.quality.find(point => point.k === 20)?.recall
  const recall = student.offline?.quality.find(point => point.k === 20)?.recall
  const percent = (value: number | null | undefined) => value == null ? '—' : `${(value * 100).toFixed(1)}%`
  const pair = (from: number | null | undefined, to: number | null | undefined, unit: string, digits = 2) =>
    from == null || to == null ? '—' : `${from.toFixed(digits)} → ${to.toFixed(digits)} ${unit}`
  return [
    { label: '磁盘包体缩减', icon: HardDrive, value: percent(student.fp16_reduction_vs_teacher), detail: pair(teacher.model.disk_fp16_mb, student.model.disk_fp16_mb, 'MiB', 1) },
    { label: 'Top-20 排序 P50', icon: Gauge, value: pair(teacher.offline?.ranking.p50_ms, student.offline?.ranking.p50_ms, 'ms'), detail: report.run?.device_name },
    { label: 'Recall@20 保持率', icon: Aperture, value: percent(baselineRecall && recall != null ? recall / baselineRecall : null), detail: report.data_split.source_file + ' · 留出评测' },
    { label: '端侧稀疏物品表', icon: Crown, value: pair(teacher.model.mobile_item_sparse_mb, student.model.mobile_item_sparse_mb, 'MiB'), detail: 'FP16 物品资产' },
  ]
})
</script>

<template>
  <HomeSpotlight :films="wallFilms" />
  <TrendingCarousel :movies="topFilms" :loading="trendingLoading" :error="trendingError" @retry="retryTrending" />

  <div class="app-frame home-discovery">
    <FilmRail id="hidden-gems" title="口碑遗珠" description="MovieLens 均分至少 3.85，评分人数 100–3,000" :movies="gems.data.value?.items || []"
      :loading="gems.loading.value" :error="gems.error.value" @retry="gems.retry" />
    <FilmRail id="decade-classics" title="经典年代漫游" :movies="classics.data.value?.items || []"
      :loading="classics.loading.value" :error="classics.error.value" @retry="classics.retry">
      <div class="decade-switch" role="group" aria-label="电影发行年代">
        <button v-for="item in decades" :key="item.year" type="button" :aria-pressed="item.year === decade" @click="decade = item.year">{{ item.name }}</button>
      </div>
    </FilmRail>
    <FilmRail id="short-films" title="今晚轻观影" description="100 分钟以内的高分电影" :movies="shortFilms.data.value?.items || []"
      :loading="shortFilms.loading.value" :error="shortFilms.error.value" @retry="shortFilms.retry" />

    <section id="personas" class="persona-section" aria-labelledby="personas-title">
      <header class="film-rail__header">
        <div><h2 id="personas-title">体验预设影迷</h2><p>切换真实 MovieLens 档案，发现不同口味的推荐。</p></div>
        <UsersRound :size="21" class="persona-section__icon" aria-hidden="true" />
      </header>
      <div v-if="personasOnHome.length" class="persona-grid">
        <button v-for="(persona, position) in personasOnHome" :key="persona.app_user_id" type="button" class="home-persona"
          :disabled="personaBusy !== null || session.restoring" :aria-pressed="session.me?.persona?.app_user_id === persona.app_user_id"
          @click="tryPersona(persona)">
          <span class="home-persona__symbol" aria-hidden="true">
            <ScanFace v-if="position === 0" :size="22" /><Aperture v-else-if="position === 1" :size="22" /><Sparkles v-else :size="22" />
          </span>
          <span class="home-persona__content">
            <strong>{{ persona.display_name }}</strong>
            <small v-if="persona.persona_tag">{{ persona.persona_tag }}</small>
            <span v-if="persona.persona_desc">{{ persona.persona_desc }}</span>
            <span v-if="persona.history_summary" class="home-persona__stats">
              <span>{{ persona.history_summary.rating_count.toLocaleString('zh-CN') }} 部已评分</span>
              <span v-if="persona.history_summary.avg_rating != null">均分 {{ persona.history_summary.avg_rating.toFixed(1) }}</span>
              <span v-if="years(persona.history_summary)">{{ years(persona.history_summary) }}</span>
            </span>
          </span>
          <span v-if="session.me?.persona?.app_user_id === persona.app_user_id" class="home-persona__selected"><Check :size="16" /> 当前</span>
        </button>
      </div>
      <RequestState v-else :loading="personasLoading" :error="personasError" empty="暂无可用的预设影迷。" @retry="retryPersonas" />
      <p v-if="personaError" class="inline-error" role="alert">{{ personaError }}</p>
    </section>

    <section id="engine-overview" class="home-engine surface" aria-labelledby="engine-overview-title">
      <header class="film-rail__header">
        <div>
          <h2 id="engine-overview-title"><FlaskConical :size="21" /> LightGNN 引擎速览</h2>
          <p>{{ engineDescription }}</p>
        </div>
        <a :href="labUrl" class="button-subtle home-engine__link">探索算法实验室</a>
      </header>
      <div v-if="metrics.length" class="home-engine__metrics">
        <article v-for="metric in metrics" :key="metric.label" class="home-engine__metric">
          <component :is="metric.icon" :size="17" aria-hidden="true" />
          <h3>{{ metric.label }}</h3>
          <p>{{ metric.value }}</p>
          <small v-if="metric.detail">{{ metric.detail }}</small>
        </article>
      </div>
      <RequestState v-else :loading="metricsLoading" :error="metricsError" empty="暂无成对模型的测评数据。" @retry="retryMetrics" />
    </section>
  </div>
</template>
