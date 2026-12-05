<script setup lang="ts">
import { Aperture, Clapperboard, Copy, Film, ScanFace, Shuffle } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { ArchiveFacet, TasteProfile } from '../api/archive'
import { genreLabel } from '../catalog'
import ChartSurface from '../lab/charts/ChartSurface.vue'
import { movieLocation } from '../movieLocation'
import ArchiveDwell from './ArchiveDwell.vue'
import PosterImage from './PosterImage.vue'
import { activityChart, distribution, genreColors, genreRose } from './archiveCharts'
import { vArchiveReveal } from './archiveMotion'

const props = defineProps<{ report: TasteProfile; facet: ArchiveFacet | null }>()
const emit = defineEmits<{ facet: [ArchiveFacet] }>()
const route = useRoute()
const coverId = ref<number>()
const copyState = ref<'copied' | 'manual'>()
const summary = computed(() => props.report.overview)
const card = computed(() => props.report.persona_card)
const bestGenres = computed(() => props.report.genre_preferences.slice(0, 8))
const keywords = computed(() => [...new Set([...card.value.badges, ...bestGenres.value.map(item => genreLabel(item.genre))])]
  .filter(keyword => keyword !== card.value.archetype_title).slice(0, 5))
const covers = computed(() => [...new Map([
  ...(props.report.highlights ?? []),
  ...[...props.report.top_directors, ...props.report.top_actors].flatMap(person => person.representative_movies),
].filter(movie => movie.poster_url || movie.alternate_poster_url).map(movie => [movie.movie_id, movie])).values()])
const heroFilm = computed(() => covers.value.find(movie => movie.movie_id === coverId.value) ?? covers.value[0])
const copyText = computed(() => {
  const { user, persona } = props.report.context
  return [`${persona?.display_name || user.display_name} · ${card.value.archetype_title}`, card.value.archetype_subtitle,
    keywords.value.join(' · '), summary.value.avg_rating == null ? '暂无评分' : `平均评分 ${summary.value.avg_rating.toFixed(2)} / 5`]
    .filter(Boolean).join('\n')
})
const meters = computed(() => [
  { label: '主流度', value: Math.round(card.value.mainstream_index * 100), hint: 'MovieLens 评分人数至少 1,000 人的影片占比' },
  { label: '小众探索度', value: card.value.niche_index == null ? null : Math.round(card.value.niche_index * 100), hint: 'MovieLens 评分人数少于 100 人的影片占比' },
  { label: '评分宽容度', value: summary.value.rating_count ? Math.round((1 - card.value.strictness_index) * 100) : null,
    hint: summary.value.rating_count ? '0.5 星对应 0%，5 星对应 100%' : '为任意一部影片评分后即可查看。' },
])
const year = new Intl.DateTimeFormat('en', { year: 'numeric', timeZone: 'Asia/Shanghai' })
const number = new Intl.NumberFormat('zh-CN')
const activityRange = computed(() => {
  const { first_activity_at: first, last_activity_at: last } = summary.value
  if (!first || !last) return '等待观影记录'
  const from = year.format(new Date(first))
  const to = year.format(new Date(last))
  return from === to ? `${from} 年` : `${from}–${to} 年`
})
const releaseRange = computed(() => {
  const { first_release_year: first, last_release_year: last } = summary.value
  if (!first || !last) return ''
  return first === last ? `${first} 年` : `${first}–${last} 年`
})
const decades = computed(() => Object.entries(props.report.decade_distribution)
  .map(([decade, count]) => ({ decade: Number(decade), label: `${decade}s`, count })).sort((a, b) => a.decade - b.decade))
const runtimeLabels = [['<=90', '≤ 90'], ['91-120', '91–120'], ['121-150', '121–150'], ['>150', '> 150']] as const
const runtimeEntries = computed<[string, number][]>(() => runtimeLabels.map(([key, label]) => [label, props.report.runtime_buckets[key] ?? 0]))
const chartRows = computed(() => [
  { key: 'genres', title: '题材偏好', detail: '按探索影片数 · 前 8 个题材', height: 169,
    option: bestGenres.value.length ? genreRose(bestGenres.value) : null },
  { key: 'activity', title: '观影活跃月份', detail: '按 UTC 自然月统计浏览和观影反馈', height: props.report.activity_timeline.length <= 3 ? 170 : 230,
    option: props.report.activity_timeline.length ? activityChart(props.report.activity_timeline) : null },
  { key: 'decades', title: '电影年代分布', detail: '按已知发行年份统计', height: 217,
    option: decades.value.length ? distribution(decades.value.map(item => [item.label, item.count]), '#bca9ff') : null },
  { key: 'runtime', title: '片长分布', detail: '单位为分钟，按已知片长统计', height: 217,
    option: runtimeEntries.value.some(([, count]) => count) ? distribution(runtimeEntries.value, '#8be0f1') : null },
] as const)
const credits = computed(() => [
  { kind: 'director', title: '常看导演', people: props.report.top_directors },
  { kind: 'actor', title: '常看演员', people: props.report.top_actors },
] as const)
const dwell = computed(() => props.report.unrated_high_dwell.filter(item => item.dwell_seconds >= 30))

function chooseGenre(genre: string) {
  emit('facet', { kind: 'genre', value: genre, label: genreLabel(genre) })
}
function chartPoint(chart: typeof chartRows.value[number]['key'], point: string) {
  if (chart === 'genres') {
    const genre = bestGenres.value.find(item => genreLabel(item.genre) === point)
    if (genre) chooseGenre(genre.genre)
  } else if (chart === 'decades') {
    const item = decades.value.find(entry => entry.label === point)
    if (item) emit('facet', { kind: 'decade', value: item.decade, label: `${item.decade} 年代` })
  } else if (chart === 'activity' && props.report.activity_timeline.some(entry => entry.month === point)) {
    emit('facet', { kind: 'month', value: point, label: point })
  } else if (chart === 'runtime') {
    const entry = runtimeLabels.find(([key, label]) => label === point && props.report.runtime_buckets[key])
    if (entry) emit('facet', { kind: 'runtime', value: entry[0], label: `${entry[1]} 分钟` })
  }
}
function nextCover() {
  const index = covers.value.findIndex(movie => movie.movie_id === heroFilm.value?.movie_id)
  coverId.value = covers.value[(index + 1) % covers.value.length]?.movie_id
}
async function copySummary() {
  try {
    await navigator.clipboard.writeText(copyText.value)
    copyState.value = 'copied'
  } catch {
    copyState.value = 'manual'
  }
}
</script>

<template>
  <div class="archive-report">
    <section v-archive-reveal class="archive-personality" aria-labelledby="taste-title">
      <div class="archive-personality__copy">
        <div class="archive-personality__eyebrow"><ScanFace :size="17" aria-hidden="true" /> 观影人格</div>
        <h2 id="taste-title">{{ card.archetype_title }}</h2>
        <p>{{ card.archetype_subtitle }}</p>
        <ul v-if="keywords.length" class="archive-keywords" aria-label="观影关键词">
          <li v-for="keyword in keywords" :key="keyword">{{ keyword }}</li>
        </ul>
        <template v-if="!report.is_cold_start">
          <dl class="archive-personality__stats">
            <div><dt>已探索影片</dt><dd>{{ number.format(summary.movie_count) }}<small> 部</small></dd></div>
            <div><dt>标记已看</dt><dd>{{ number.format(summary.watched_count) }}<small> 部</small></dd></div>
            <div>
              <dt>平均评分</dt>
              <dd v-if="summary.avg_rating != null">{{ summary.avg_rating.toFixed(2) }}<small> / 5</small></dd>
              <dd v-else class="archive-stat-hint">给影片打分后显示</dd>
            </div>
            <div><dt>活动跨度</dt><dd>{{ activityRange }}</dd></div>
          </dl>
          <p v-if="releaseRange" class="archive-release-range">影片发行跨度 {{ releaseRange }}</p>
          <div class="archive-personality__actions">
            <button type="button" @click="copySummary"><Copy :size="15" aria-hidden="true" /> 复制人格摘要</button>
            <span v-if="copyState === 'copied'" role="status">已复制</span>
          </div>
          <label v-if="copyState === 'manual'" class="archive-copy-fallback">可选中下方文字手动复制
            <textarea readonly :value="copyText" rows="3" />
          </label>
        </template>
        <RouterLink v-else :to="{ name: 'catalog' }" class="button-primary">去电影库探索</RouterLink>
      </div>
      <div v-if="heroFilm && !report.is_cold_start" class="archive-personality__cover">
        <RouterLink class="archive-personality__film" :to="movieLocation(route, heroFilm.movie_id)" :aria-label="`查看${heroFilm.title}`">
          <PosterImage :key="heroFilm.movie_id" :title="heroFilm.title" :src="heroFilm.poster_url" :alternate="heroFilm.alternate_poster_url" size="w342" eager />
          <span aria-live="polite">{{ heroFilm.title }}</span>
        </RouterLink>
        <button v-if="covers.length > 1" type="button" class="archive-cover-cycle" @click="nextCover">
          <Shuffle :size="14" aria-hidden="true" /> 切换封面
        </button>
      </div>
      <Aperture v-else class="archive-personality__empty" :size="104" :stroke-width="1" aria-hidden="true" />
    </section>

    <template v-if="!report.is_cold_start">
      <section v-archive-reveal class="archive-highlights surface" aria-labelledby="archive-highlights-title">
        <h3 id="archive-highlights-title"><Film :size="18" aria-hidden="true" /> 银幕高光</h3>
        <ul v-if="report.highlights?.length" class="archive-highlights__list">
          <li v-for="movie in report.highlights" :key="movie.movie_id">
            <RouterLink :to="movieLocation(route, movie.movie_id)">
              <PosterImage :title="movie.title" :src="movie.poster_url" :alternate="movie.alternate_poster_url" size="w185" />
              <span><strong>{{ movie.title }}</strong><small>{{ [movie.release_year, movie.is_favorite ? '喜欢' : '',
                movie.rating != null ? movie.rating.toFixed(1) + ' 星' : ''].filter(Boolean).join(' · ') }}</small></span>
            </RouterLink>
          </li>
        </ul>
        <p v-else class="archive-empty">喜欢或打了至少 4 星的影片会出现在这里。</p>
      </section>

      <dl class="archive-meters">
        <div v-for="metric in meters" :key="metric.label" v-archive-reveal class="archive-meter surface">
          <div>
            <dt>{{ metric.label }}</dt>
            <dd v-if="metric.value != null" :data-archive-percent="metric.value">{{ metric.value }}%</dd>
            <dd v-else class="archive-stat-hint">{{ metric.label === '评分宽容度' ? '等待评分' : '暂无数据' }}</dd>
          </div>
          <div v-if="metric.value != null" role="progressbar" :aria-label="metric.label" :aria-valuenow="metric.value" class="archive-meter__track">
            <span class="archive-meter__fill" :style="{ width: metric.value + '%' }"></span>
          </div>
          <small>{{ metric.hint }}</small>
        </div>
      </dl>

      <div class="archive-chart-grid">
        <article v-for="chart in chartRows" :key="chart.key" v-archive-reveal class="archive-chart surface">
          <header class="archive-chart__header">
            <div><h3>{{ chart.title }}</h3><p>{{ chart.detail }}</p></div>
            <select v-if="chart.key === 'decades' && chart.option" aria-label="按年代筛选足迹"
              :value="facet?.kind === 'decade' ? facet.value + 's' : ''" @change="chartPoint('decades', ($event.target as HTMLSelectElement).value)">
              <option value="" disabled>筛选年代</option>
              <option v-for="entry in decades" :key="entry.decade" :value="entry.label">{{ entry.decade }} 年代</option>
            </select>
            <select v-if="chart.key === 'activity' && chart.option" aria-label="按月份筛选足迹"
              :value="facet?.kind === 'month' ? facet.value : ''" @change="chartPoint('activity', ($event.target as HTMLSelectElement).value)">
              <option value="" disabled>筛选月份</option>
              <option v-for="entry in report.activity_timeline" :key="entry.month" :value="entry.month">{{ entry.month }}</option>
            </select>
            <select v-if="chart.key === 'runtime' && chart.option" aria-label="按片长筛选足迹"
              :value="facet?.kind === 'runtime' ? runtimeLabels.find(([key]) => key === facet?.value)?.[1] : ''"
              @change="chartPoint('runtime', ($event.target as HTMLSelectElement).value)">
              <option value="" disabled>筛选片长</option>
              <option v-for="[key, label] in runtimeLabels" :key="key" :value="label" :disabled="!report.runtime_buckets[key]">{{ label }} 分钟</option>
            </select>
          </header>
          <ChartSurface v-if="chart.option" :option="chart.option" :label="chart.title" :height="chart.height" defer @point="chartPoint(chart.key, $event)" />
          <p v-else class="archive-empty">暂无足够记录，浏览影片后会陆续补全。</p>
          <ul v-if="chart.key === 'genres' && bestGenres.length" class="archive-genre-legend" aria-label="按题材筛选足迹">
            <li v-for="(entry, index) in bestGenres" :key="entry.genre">
              <button type="button" :aria-pressed="facet?.kind === 'genre' && facet.value === entry.genre" @click="chooseGenre(entry.genre)">
                <span class="archive-genre-legend__dot" :style="{ background: genreColors[index] }" aria-hidden="true"></span>
                <span>{{ genreLabel(entry.genre) }}</span><small>{{ number.format(entry.movie_count) }}</small>
              </button>
            </li>
          </ul>
        </article>
      </div>

      <div class="archive-credit-grid">
        <section v-for="credit in credits" :key="credit.kind" v-archive-reveal class="archive-credit surface">
          <h3><Clapperboard :size="18" aria-hidden="true" /> {{ credit.title }}</h3>
          <ol v-if="credit.people.length" class="archive-credit__list">
            <li v-for="(person, index) in credit.people" :key="person.name">
              <span class="archive-credit__rank">{{ index + 1 }}</span>
              <div class="archive-credit__person">
                <button type="button" :aria-pressed="facet?.kind === credit.kind && facet.value === person.name"
                  @click="emit('facet', { kind: credit.kind, value: person.name, label: person.name })">{{ person.name }}</button>
                <div class="archive-credit__films">
                  <RouterLink v-for="movie in person.representative_movies" :key="movie.movie_id" :to="movieLocation(route, movie.movie_id)" :title="movie.title">
                    {{ movie.title }}
                  </RouterLink>
                </div>
              </div>
              <span class="archive-credit__count">{{ number.format(person.movie_count) }} 部</span>
            </li>
          </ol>
          <p v-else class="archive-empty">还没有可归入此处的主创记录。</p>
        </section>
      </div>

      <ArchiveDwell v-if="summary.view_count" :items="dwell" />
    </template>
  </div>
</template>
