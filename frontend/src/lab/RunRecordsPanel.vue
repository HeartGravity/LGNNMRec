<script setup lang="ts">
import { ArrowRight, ChevronLeft, ChevronRight, Clock3, RefreshCw } from 'lucide-vue-next'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { runChannel } from '../api/daily'
import { accountContext, session, sessionApi } from '../api/session'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import RunGraph from './charts/RunGraph.vue'
import RunContextCard from './RunContextCard.vue'
import RunEvidence from './RunEvidence.vue'
import RunLayerDetails from './RunLayerDetails.vue'
import RunTimingChart from './RunTimingChart.vue'
import { duration, formatRunTime, modelStates, runModelLabel, strategyLabels, type RunDetail, type RunList } from './runTypes'

const props = defineProps<{ active: boolean; record: RunDetail | null; runId: string; loading: boolean; error: string }>()
const emit = defineEmits<{ select: [id: string]; 'select-default': [id: string]; compare: [id: string]; retry: [] }>()
const recommendationsHref = `${import.meta.env.BASE_URL}recommendations`
const page = ref(1)
const film = ref<number | null>(null)
const { data: list, loading: listLoading, error: listError, retry: refresh } = useRequest(
  () => [accountContext.value, page.value],
  signal => accountContext.value ? sessionApi<RunList>('/me/recommendation-runs', { signal, params: { page: page.value } }) : Promise.resolve(null),
  () => accountContext.value,
)
watch(accountContext, () => { page.value = 1 })
watch(() => props.record?.run_id, () => { film.value = props.record?.result.items[0]?.movie.movie_id ?? null }, { immediate: true })
watch([list, () => props.runId, () => props.active], ([value, id, active]) => {
  if (!id && active && value?.items.length) emit('select-default', value.items[0].run_id)
}, { immediate: true })

function refreshVisible() {
  if (props.active && !document.hidden && accountContext.value && !listLoading.value) refresh()
}
let channel: BroadcastChannel | undefined
let timer: number | undefined
onMounted(() => {
  if (typeof BroadcastChannel !== 'undefined') {
    channel = new BroadcastChannel(runChannel)
    channel.addEventListener('message', refreshVisible)
  }
  document.addEventListener('visibilitychange', refreshVisible)
  timer = window.setInterval(refreshVisible, 5000)
})
watch(() => props.active, active => { if (active) refreshVisible() })
onBeforeUnmount(() => {
  channel?.close()
  window.clearInterval(timer)
  document.removeEventListener('visibilitychange', refreshVisible)
})
</script>

<template>
  <section class="lab-section lab-runs" aria-labelledby="runs-title">
    <div class="lab-section-head lab-run-heading">
      <div><h2 id="runs-title">推理记录</h2><p>回看每次「每日推荐」的输入、执行阶段和最终片单。</p></div>
      <a :href="recommendationsHref" class="button-subtle">前往每日推荐 <ArrowRight :size="15" aria-hidden="true" /></a>
    </div>
    <RequestState v-if="session.restoring" loading />
    <RequestState v-else-if="!accountContext" empty="请在电影门户登录或以访客身份生成片单，回到此处查看本次推理。" />
    <div v-else class="lab-run-workspace">
      <aside class="lab-card lab-run-library" aria-label="最近推理记录">
        <div class="lab-card__header">
          <h3><Clock3 :size="17" aria-hidden="true" /> 最近运行 <small v-if="list">{{ list.total }}</small></h3>
          <button class="lab-run-refresh" type="button" aria-label="刷新推理记录" :disabled="listLoading" @click="refresh"><RefreshCw :size="15" aria-hidden="true" /></button>
        </div>
        <RequestState v-if="!list?.items.length" :loading="listLoading" :error="listError" empty="本账号还没有推荐记录。" @retry="refresh" />
        <template v-else>
          <p v-if="listError" class="lab-error" role="alert">{{ listError }}</p>
          <ol class="lab-run-list">
            <li v-for="item in list.items" :key="item.run_id">
              <button type="button" :aria-current="item.run_id === runId ? 'true' : undefined" @click="emit('select', item.run_id)">
                <span><strong>{{ item.model_key ?? 'MovieLens 精选' }}</strong><small>{{ duration(item.execution_ms) }}</small></span>
                <span><time :datetime="item.created_at">{{ formatRunTime(item.created_at) }}</time><small>{{ strategyLabels[item.strategy] }}</small></span>
              </button>
            </li>
          </ol>
          <div v-if="list.total > list.page_size" class="lab-run-pages">
            <button type="button" aria-label="上一页" :disabled="page <= 1 || listLoading" @click="page--"><ChevronLeft :size="17" /></button>
            <small>{{ page }} / {{ Math.ceil(list.total / list.page_size) }}</small>
            <button type="button" aria-label="下一页" :disabled="page * list.page_size >= list.total || listLoading" @click="page++"><ChevronRight :size="17" /></button>
          </div>
        </template>
      </aside>

      <RequestState v-if="!record" :loading="loading && Boolean(runId)" :error="error" empty="选中一条运行后查看详情。" @retry="emit('retry')" />
      <div v-else class="lab-run-main">
        <header class="lab-card lab-run-identity">
          <div><span class="lab-run-kicker">{{ strategyLabels[record.result.strategy] }}</span><h3>{{ runModelLabel(record) }}</h3>
            <p><time :datetime="record.created_at">{{ formatRunTime(record.created_at) }}</time> · {{ record.run_id.slice(0, 8) }}<template v-if="record.model_state"> · {{ modelStates[record.model_state] }}</template></p>
          </div>
          <button v-if="record.context.comparable" class="button-subtle" type="button" @click="emit('compare', record.run_id)">加入在线对比 <ArrowRight :size="16" aria-hidden="true" /></button>
          <span v-else class="lab-run-note">有种子影片或索引用户的记录可进行模型对比。</span>
        </header>
        <div class="lab-run-kpis">
          <div><span>推荐执行</span><strong>{{ duration(record.timings.execution_ms) }}</strong></div>
          <div><span>模型推理</span><strong>{{ duration(record.timings.inference_ms) }}</strong></div>
          <div><span>候选影片</span><strong>{{ record.result.candidate_count }}</strong></div>
          <div><span>偏好重排</span><strong>{{ duration(record.timings.rerank_ms) }}</strong></div>
        </div>
        <div class="lab-run-split">
          <article class="lab-card">
            <h3>阶段耗时</h3>
            <RunTimingChart :baseline="record" />
            <p>交互快照 {{ duration(record.timings.context_ms) }}<template v-if="record.model_state === 'loaded'"> · FP16 载入 {{ duration(record.timings.artifact_load_ms) }} · 全图传播 {{ duration(record.timings.propagation_ms) }}</template></p>
            <p v-if="record.result.test_evaluation?.relevant_count">tstMat · Hit@20 {{ record.result.test_evaluation.hits }} 部 / {{ record.result.test_evaluation.relevant_count }} 条相关交互</p>
          </article>
          <RunContextCard :context="record.context" />
        </div>
        <article class="lab-card lab-run-graph-card">
          <div class="lab-card__header"><div><h3>推荐推理图</h3><p v-if="record.fallback === 'no_seeds'">当前快照缺少图推理输入，本次使用热门候选。</p><p v-else-if="record.fallback">模型未产出可用候选，本次转入热门候选。</p><p v-else-if="record.context.indexed_user">已索引用户复用 {{ record.model?.layers }} 层传播后的嵌入。虚线可显示所选影片的参考相似度。</p><p v-else>种子影片参与分层聚合，点击影片节点回看候选位次和重排证据。</p></div></div>
          <RunGraph :analysis="record" :active="film" @select="film = $event" />
          <label v-if="record.result.items.length" class="lab-run-select">查看片单影片
            <select v-model="film" class="lab-select"><option v-for="item in record.result.items" :key="item.movie.movie_id" :value="item.movie.movie_id">#{{ item.rank }} {{ item.movie.title }}</option></select>
          </label>
          <RunEvidence :analysis="record" :movie-id="film" />
          <RunLayerDetails :analysis="record" />
        </article>
      </div>
    </div>
  </section>
</template>
