<script setup lang="ts">
import { Aperture, Clapperboard, Clock3, ScanFace, Star } from 'lucide-vue-next'
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import type { TasteProfile } from '../api/archive'
import { genreLabel } from '../catalog'
import ChartSurface from '../lab/charts/ChartSurface.vue'
import { movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'
import { activityChart, distribution, genreRose } from './archiveCharts'

const props = defineProps<{ report: TasteProfile }>()
const route = useRoute()
const summary = computed(() => props.report.overview)
const card = computed(() => props.report.persona_card)
const bestGenres = computed(() => props.report.genre_preferences.slice(0, 8))
const keywords = computed(() => [...new Set([...card.value.badges, ...bestGenres.value.map(item => genreLabel(item.genre))])]
  .filter(keyword => keyword !== card.value.archetype_title).slice(0, 5))
const heroFilm = computed(() => [...props.report.top_directors, ...props.report.top_actors]
  .flatMap(person => person.representative_movies).find(movie => movie.poster_url || movie.alternate_poster_url))
const metrics = computed(() => [
  { label: '主流度', value: card.value.mainstream_index, hint: 'MovieLens 评分人数 ≥ 1 万的影片占比' },
  { label: '小众探索度', value: 1 - card.value.mainstream_index, hint: 'MovieLens 评分人数少于 1 万的影片占比' },
  { label: '评分宽容度', value: summary.value.rating_count ? 1 - card.value.strictness_index : null, hint: '按个人均分换算，0.5 星为 0%，5 星为 100%' },
])
const year = new Intl.DateTimeFormat('en', { year: 'numeric', timeZone: 'Asia/Shanghai' })
function span(first: string | null, last: string | null) {
  if (!first || !last) return '—'
  const from = year.format(new Date(first))
  const to = year.format(new Date(last))
  return from === to ? `${from} 年` : `${from}–${to} 年`
}
const releaseRange = computed(() => {
  const { first_release_year: first, last_release_year: last } = summary.value
  if (!first || !last) return ''
  return first === last ? `${first} 年` : `${first}–${last} 年`
})
const number = new Intl.NumberFormat('zh-CN')
const decadeEntries = computed<[string, number][]>(() => Object.entries(props.report.decade_distribution)
  .sort(([a], [b]) => Number(a) - Number(b)).map(([decade, count]) => [`${decade}s`, count]))
const runtimeLabels = [['<=90', '≤ 90'], ['91-120', '91–120'], ['121-150', '121–150'], ['>150', '> 150']] as const
const runtimeEntries = computed<[string, number][]>(() => runtimeLabels.map(([key, label]) => [label, props.report.runtime_buckets[key] ?? 0]))
const chartRows = computed(() => [
  { key: 'genres', title: '题材偏好', detail: '按探索影片数 · 前 8 个题材', option: bestGenres.value.length ? genreRose(bestGenres.value) : null },
  { key: 'activity', title: '观影活跃月份', detail: '按 UTC 自然月统计浏览和观影反馈', option: props.report.activity_timeline.length ? activityChart(props.report.activity_timeline) : null },
  { key: 'decades', title: '电影年代分布', detail: '按已知发行年份统计', option: decadeEntries.value.length ? distribution(decadeEntries.value, '#bca9ff') : null },
  { key: 'runtime', title: '片长分布', detail: '单位为分钟，按已知片长统计', option: runtimeEntries.value.some(([, count]) => count) ? distribution(runtimeEntries.value, '#8be0f1') : null },
])
const credits = computed(() => [
  { title: '常看导演', people: props.report.top_directors },
  { title: '常看演员', people: props.report.top_actors },
])
const dwell = computed(() => props.report.unrated_high_dwell.filter(item => item.dwell_seconds >= 30))
function duration(seconds: number) {
  const minutes = Math.floor(seconds / 60)
  const rest = seconds % 60
  return minutes ? `${minutes} 分 ${rest} 秒` : `${rest} 秒`
}
</script>

<template>
  <div class="archive-report">
    <section class="archive-personality" aria-labelledby="taste-title">
      <div class="archive-personality__copy">
        <div class="archive-personality__eyebrow"><ScanFace :size="17" aria-hidden="true" /> 观影人格</div>
        <h2 id="taste-title">{{ card.archetype_title }}</h2>
        <p>{{ card.archetype_subtitle }}</p>
        <ul v-if="keywords.length" class="archive-keywords" aria-label="观影关键词">
          <li v-for="keyword in keywords" :key="keyword">{{ keyword }}</li>
        </ul>
        <dl v-if="!report.is_cold_start" class="archive-personality__stats">
          <div><dt>已探索影片</dt><dd>{{ number.format(summary.movie_count) }}<small> 部</small></dd></div>
          <div><dt>标记已看</dt><dd>{{ number.format(summary.watched_count) }}<small> 部</small></dd></div>
          <div><dt>平均评分</dt><dd>{{ summary.avg_rating == null ? '—' : summary.avg_rating.toFixed(2) }}<small v-if="summary.avg_rating != null"> / 5</small></dd></div>
          <div><dt>活动跨度</dt><dd>{{ span(summary.first_activity_at, summary.last_activity_at) }}</dd></div>
        </dl>
        <p v-if="releaseRange" class="archive-release-range">影片发行跨度 {{ releaseRange }}</p>
        <RouterLink v-if="report.is_cold_start" :to="{ name: 'catalog' }" class="button-primary">去电影库探索</RouterLink>
      </div>
      <RouterLink v-if="heroFilm && !report.is_cold_start" class="archive-personality__film" :to="movieLocation(route, heroFilm.movie_id)" :aria-label="`查看${heroFilm.title}`">
        <PosterImage :title="heroFilm.title" :src="heroFilm.poster_url" :alternate="heroFilm.alternate_poster_url" size="w342" eager />
        <span>{{ heroFilm.title }}</span>
      </RouterLink>
      <Aperture v-else class="archive-personality__empty" :size="104" :stroke-width="1" aria-hidden="true" />
    </section>

    <template v-if="!report.is_cold_start">
      <dl class="archive-meters">
        <div v-for="metric in metrics" :key="metric.label" class="archive-meter surface">
          <div><dt>{{ metric.label }}</dt><dd>{{ metric.value == null ? '—' : Math.round(metric.value * 100) + '%' }}</dd></div>
          <progress v-if="metric.value != null" :value="metric.value" max="1" :aria-label="metric.label" />
          <small>{{ metric.value == null ? '评价电影后生成' : metric.hint }}</small>
        </div>
      </dl>

      <div class="archive-chart-grid">
        <article v-for="chart in chartRows" :key="chart.key" class="archive-chart surface">
          <h3>{{ chart.title }}</h3><p>{{ chart.detail }}</p>
          <ChartSurface v-if="chart.option" :option="chart.option" :label="chart.title" :height="242" />
          <p v-else class="archive-empty">暂无可展示的数据。</p>
        </article>
      </div>

      <div class="archive-credit-grid">
        <section v-for="credit in credits" :key="credit.title" class="archive-credit surface">
          <h3><Clapperboard :size="18" aria-hidden="true" /> {{ credit.title }}</h3>
          <ol v-if="credit.people.length" class="archive-credit__list">
            <li v-for="(person, index) in credit.people" :key="person.name">
              <span class="archive-credit__rank">{{ index + 1 }}</span>
              <div class="archive-credit__person">
                <strong>{{ person.name }}</strong>
                <div class="archive-credit__films">
                  <RouterLink v-for="movie in person.representative_movies" :key="movie.movie_id" :to="movieLocation(route, movie.movie_id)" :title="movie.title">
                    {{ movie.title }}
                  </RouterLink>
                </div>
              </div>
              <span class="archive-credit__count">{{ number.format(person.movie_count) }} 部</span>
            </li>
          </ol>
          <p v-else class="archive-empty">暂无主创记录。</p>
        </section>
      </div>

      <section v-if="summary.view_count" class="archive-dwell surface" aria-labelledby="archive-dwell-title">
        <h3 id="archive-dwell-title"><Clock3 :size="18" aria-hidden="true" /> 深度浏览但未评分</h3>
        <p class="muted">详情页在前台累计停留至少 30 秒的影片。</p>
        <ul v-if="dwell.length" class="archive-dwell__list">
          <li v-for="item in dwell" :key="item.movie.movie_id">
            <RouterLink :to="movieLocation(route, item.movie.movie_id, 'rate')">
              <PosterImage :title="item.movie.title" :src="item.movie.poster_url" :alternate="item.movie.alternate_poster_url" size="w185" />
              <span><strong>{{ item.movie.title }}</strong><small>{{ duration(item.dwell_seconds) }} · {{ item.view_count }} 次浏览</small></span>
              <Star :size="17" aria-hidden="true" />
            </RouterLink>
          </li>
        </ul>
        <p v-else class="archive-empty">暂无达到停留时长的待评分影片。</p>
      </section>
    </template>
  </div>
</template>
