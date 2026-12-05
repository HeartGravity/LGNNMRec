<script setup lang="ts">
import { ElButton, ElOption, ElPagination, ElSelect } from 'element-plus'
import { computed, ref } from 'vue'
import { useRoute, useRouter, type LocationQueryRaw } from 'vue-router'
import { api } from '../api/client'
import type { CatalogMovie, Page } from '../api/types'
import { catalogYears, genreLabel } from '../catalog'
import CatalogFilters from '../components/CatalogFilters.vue'
import MovieCard from '../components/MovieCard.vue'
import RequestState from '../components/RequestState.vue'
import { useRequest } from '../composables/useRequest'
import './catalog.css'

const route = useRoute()
const router = useRouter()
const size = 25
const defaultSort = 'most_rated'
const sorts = [
  { value: defaultSort, label: '按热度排序' },
  { value: 'newest', label: '按上映时间' },
  { value: 'combined_rating', label: '按评分排序' },
] as const
const activeSide = ref<'years' | 'genres' | null>(null)
const q = computed(() => typeof route.query.q === 'string' ? route.query.q.trim().slice(0, 120) : '')
const genre = computed(() => typeof route.query.genre === 'string' ? route.query.genre.trim().slice(0, 40) : '')
const sort = computed(() => {
  const value = route.query.sort
  if (value === 'popular') return defaultSort
  if (value === 'rating') return 'combined_rating'
  return sorts.find(item => item.value === value)?.value ?? defaultSort
})
const page = computed(() => Math.max(1, Math.min(1_000_000, Number.parseInt(String(route.query.page), 10) || 1)))
const modelOnly = computed(() => route.query.model_only === 'true')

function parseYear(value: unknown) {
  const year = typeof value === 'string' ? Number(value) : 0
  return Number.isInteger(year) && year >= 1870 && year <= 2100 ? year : undefined
}

const years = computed(() => {
  const year = parseYear(route.query.year)
  if (year) return { year, min: undefined, max: undefined }
  const min = parseYear(route.query.year_min)
  const max = parseYear(route.query.year_max)
  return min && max && min > max ? { min: undefined, max: undefined } : { min, max }
})
const yearIndex = computed(() => years.value.year ? -1
  : catalogYears.findIndex(option => option.min === years.value.min && option.max === years.value.max))
const yearLabel = computed(() => {
  const { year, min, max } = years.value
  if (year) return String(year)
  if (min || max) return catalogYears[yearIndex.value]?.label ?? `${min ?? ''}–${max ?? ''}`
  return ''
})
const activeFilters = computed(() => [yearLabel.value, genre.value ? genreLabel(genre.value) : '', modelOnly.value ? '模型目录' : ''].filter(Boolean))

const { data: result, loading, error, retry } = useRequest(
  () => [q.value, genre.value, sort.value, page.value, years.value, modelOnly.value],
  signal => api<Page<CatalogMovie>>('/movies', {
    signal, params: {
      q: q.value, genre: genre.value, sort: sort.value, page: page.value,
      page_size: size, has_year: true, year: years.value.year, year_min: years.value.min, year_max: years.value.max,
      model_only: modelOnly.value || undefined,
    },
  }),
)

function changeQuery(patch: LocationQueryRaw) {
  void router.push({ name: 'catalog', query: { ...route.query, page: undefined, ...patch } })
}

function selectYears(index: number) {
  const range = catalogYears[index]
  if (range) changeQuery({ year: undefined, year_min: range.min, year_max: range.max })
}
</script>

<template>
  <section id="catalog" class="catalog-section" aria-labelledby="catalog-title">
    <div class="catalog-content" :inert="activeSide !== null">
      <div class="section-heading">
        <div>
          <h1 id="catalog-title">{{ q ? '搜索结果' : '浏览电影库' }}</h1>
          <p v-if="q || result || activeFilters.length" class="muted catalog-status" role="status">
            {{ [q ? `“${q}”` : '', ...activeFilters, result ? `${result.total.toLocaleString('zh-CN')} 部电影` : ''].filter(Boolean).join(' · ') }}
          </p>
        </div>
        <div class="catalog-sort">
          <ElSelect :model-value="sort" aria-label="排序方式" @change="changeQuery({ sort: $event === defaultSort ? undefined : $event })">
            <ElOption v-for="item in sorts" :key="item.value" :value="item.value" :label="item.label" />
          </ElSelect>
        </div>
      </div>

      <template v-if="result?.items.length">
        <div class="movie-grid">
          <MovieCard v-for="(movie, index) in result.items" :key="movie.movie_id" :movie="movie" :eager="index < 5"
            :combined-rating="sort === 'combined_rating' ? movie.combined_rating : undefined" />
        </div>
        <div v-if="result.total > size" class="pagination-wrap">
          <ElPagination
            layout="prev, pager, next" :pager-count="5" :page-size="size" :total="result.total" :current-page="page"
            @current-change="changeQuery({ page: $event === 1 ? undefined : $event })"
          />
        </div>
      </template>
      <RequestState v-else grid :loading="loading" :error="error" empty="没有找到符合条件的电影。" @retry="retry">
        <ElButton v-if="!error && !loading && (q || activeFilters.length || page > 1)" @click="router.push({ name: 'catalog' })">
          查看全部电影
        </ElButton>
      </RequestState>
    </div>
    <CatalogFilters v-model="activeSide" :year-index="yearIndex" :genre="genre"
      @select-years="selectYears" @select-genre="changeQuery({ genre: $event || undefined })" />
  </section>
</template>
