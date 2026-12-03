<script setup lang="ts">
import { ArrowLeft, ArrowRight, BrainCircuit, Check, Coffee, Compass, Flame, Heart, Link2, Moon, RefreshCw, Sparkles, X } from 'lucide-vue-next'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api } from '../api/client'
import { eras, moodOf, runtimes, type DailySelection, type Mood, type TuningPreview } from '../api/daily'
import { accountContext, sessionApi } from '../api/session'
import type { Movie } from '../api/types'
import { genreLabel } from '../catalog'
import { useRequest } from '../composables/useRequest'
import PosterImage from './PosterImage.vue'
import RequestState from './RequestState.vue'

const props = defineProps<{ initial: DailySelection; firstVisit: boolean; busy: boolean; error: string }>()
const emit = defineEmits<{ apply: [DailySelection]; skip: []; close: [] }>()
const moods = [
  { id: 'energy', color: '#ff9d87', label: '肾上腺素飙升', tone: '动作与速度', detail: '追逐、冒险与让人屏息的对决', icon: Flame, genres: ['Action', 'Adventure', 'Thriller'] },
  { id: 'twist', color: '#c9b0ff', label: '烧脑反转', tone: '悬念与谜题', detail: '追着线索入局，等一个意外结局', icon: BrainCircuit, genres: ['Mystery', 'Crime', 'Sci-Fi'] },
  { id: 'easy', color: '#ffca83', label: '轻松下饭', tone: '笑点密集', detail: '轻快的喜剧、动画与合家欢故事', icon: Coffee, genres: ['Comedy', 'Animation', 'Children'] },
  { id: 'comfort', color: '#8edfc5', label: '深夜治愈', tone: '柔软的故事', detail: '在爱情、剧情与歌舞里慢慢放松', icon: Moon, genres: ['Romance', 'Drama', 'Musical'] },
  { id: 'epic', color: '#95c8f8', label: '史诗沉浸', tone: '进入另一个世界', detail: '从奇幻冒险走入辽阔的史诗世界', icon: Compass, genres: ['Fantasy', 'Adventure', 'War'] },
] as const
type MoodPreset = typeof moods[number]
const dialog = ref<HTMLDialogElement>()
const stepHeading = ref<HTMLElement>()
const scrollArea = ref<HTMLElement>()
const step = ref(1)
const draft = ref<DailySelection>({ ...props.initial, genres: [...props.initial.genres], anchors: [...props.initial.anchors] })
const activeMoods = ref(moods.filter(mood => props.initial.moodIds?.includes(mood.id) && mood.genres.some(genre => draft.value.genres.includes(genre))))
const manualGenres = new Set(props.initial.manualGenres ?? props.initial.genres)
const batch = ref(0)
const debounced = ref<Mood>(moodOf(draft.value))
watch(() => moodOf(draft.value), (value, _, cleanup) => {
  batch.value = 0
  const timer = window.setTimeout(() => { debounced.value = value }, 160)
  cleanup(() => window.clearTimeout(timer))
}, { deep: true })

const genreOptions = useRequest(() => 'daily-genres', signal => api<string[]>('/movies/genres', { signal }))
const preview = useRequest(
  () => [accountContext.value, debounced.value, step.value === 3 ? batch.value : null],
  signal => sessionApi<TuningPreview>('/me/recommendations/tuning', {
    signal, params: { ...debounced.value, batch: step.value === 3 ? batch.value : undefined },
  }),
  () => accountContext.value,
)

const steps = ['挑个氛围', '调节节奏', '选片定锚']
const groups = computed(() => {
  const available = (genreOptions.data.value ?? []).filter(name => name !== '(no genres listed)')
  const motion = ['Action', 'Adventure', 'Thriller', 'Crime', 'Mystery', 'Horror', 'War', 'Western', 'Sci-Fi', 'Fantasy']
  return [
    { title: '类型与想象', genres: available.filter(name => motion.includes(name)) },
    { title: '情绪与故事', genres: available.filter(name => !motion.includes(name)) },
  ]
})
const selectedIds = computed(() => new Set(draft.value.anchors.map(movie => movie.movie_id)))
const needed = computed(() => Math.max(0, 2 - draft.value.anchors.length))
const canGenerate = computed(() => !props.firstVisit || needed.value === 0)
const number = new Intl.NumberFormat('zh-CN')
const formatCount = (value: number) => number.format(value)
const linkedGenres = computed(() => {
  const links = new Map<string, MoodPreset[]>()
  for (const mood of activeMoods.value) {
    for (const genre of mood.genres) {
      if (draft.value.genres.includes(genre)) links.set(genre, [...(links.get(genre) ?? []), mood])
    }
  }
  return links
})

onMounted(() => dialog.value?.showModal())
onBeforeUnmount(() => dialog.value?.close())

function toggleGenre(genre: string) {
  if (draft.value.genres.includes(genre)) {
    manualGenres.delete(genre)
    draft.value.genres = draft.value.genres.filter(value => value !== genre)
    activeMoods.value = activeMoods.value.filter(mood => mood.genres.some(value => draft.value.genres.includes(value)))
  } else {
    manualGenres.add(genre)
    draft.value.genres = [...draft.value.genres, genre]
  }
}
function moodActive(mood: MoodPreset) {
  return activeMoods.value.some(active => active.id === mood.id)
}
function toggleMood(mood: MoodPreset) {
  if (moodActive(mood)) {
    activeMoods.value = activeMoods.value.filter(active => active.id !== mood.id)
    const related = new Set<string>(mood.genres)
    draft.value.genres = draft.value.genres.filter(genre => !related.has(genre) || manualGenres.has(genre) || linkedGenres.value.has(genre))
    return
  }
  const available = genreOptions.data.value
  const included = available ? mood.genres.filter(genre => available.includes(genre)) : mood.genres
  if (!included.length) return
  activeMoods.value = [...activeMoods.value, mood]
  draft.value.genres = [...new Set([...draft.value.genres, ...included])]
}
function toggleFilm(film: Pick<Movie, 'movie_id' | 'title'>) {
  if (selectedIds.value.has(film.movie_id)) draft.value.anchors = draft.value.anchors.filter(item => item.movie_id !== film.movie_id)
  else if (draft.value.anchors.length < 3) draft.value.anchors = [...draft.value.anchors, { movie_id: film.movie_id, title: film.title }]
}
async function goTo(next: number) {
  if (step.value === next) return
  debounced.value = moodOf(draft.value)
  step.value = next
  await nextTick()
  if (scrollArea.value) scrollArea.value.scrollTop = 0
  stepHeading.value?.focus({ preventScroll: true })
}
function close() {
  if (!props.busy) emit('close')
}
function apply() {
  emit('apply', { ...draft.value, moodIds: activeMoods.value.map(mood => mood.id), manualGenres: [...manualGenres] })
}
</script>

<template>
  <dialog ref="dialog" class="daily-dialog daily-dialog--wizard" aria-labelledby="onboarding-title" @cancel.prevent="close" @click.self="close">
    <div class="daily-wizard">
      <header class="daily-wizard__header">
        <h2 id="onboarding-title" tabindex="-1" autofocus>今天想看什么？</h2>
        <button class="daily-icon-button daily-dialog__close" type="button" aria-label="关闭观影偏好" :disabled="busy" @click="close"><X :size="18" aria-hidden="true" /></button>
      </header>
      <div class="daily-wizard__progress">
        <h3 ref="stepHeading" tabindex="-1">{{ steps[step - 1] }}</h3>
        <ol class="daily-steps" aria-label="定制进度">
          <li v-for="(label, position) in steps" :key="label">
            <button type="button" :disabled="busy || position + 1 > step" :aria-current="position + 1 === step ? 'step' : undefined"
              @click="goTo(position + 1)">
              <span aria-hidden="true"><Check v-if="position + 1 < step" :size="13" />{{ position + 1 < step ? '' : position + 1 }}</span>{{ label }}
            </button>
          </li>
        </ol>
      </div>
      <div ref="scrollArea" class="daily-wizard__body">
        <div v-if="step === 1" class="daily-wizard__section">
          <div class="daily-moods" role="group" aria-label="观影氛围">
            <button v-for="mood in moods" :key="mood.id" class="daily-mood" type="button" :style="{ '--mood-color': mood.color }"
              :aria-pressed="moodActive(mood)" :aria-label="mood.label" :aria-describedby="`daily-mood-${mood.id}`" @click="toggleMood(mood)">
              <component :is="mood.icon" :size="22" aria-hidden="true" />
              <Check v-if="moodActive(mood)" class="daily-mood__check" :size="14" aria-hidden="true" />
              <strong>{{ mood.label }}</strong>
              <small :id="`daily-mood-${mood.id}`">{{ moodActive(mood) ? mood.detail : mood.tone }}</small>
            </button>
          </div>
          <div class="daily-genres">
            <div class="daily-genres__heading"><h4>按题材精确选择</h4><small v-if="draft.genres.length">{{ draft.genres.length }} 项已选</small></div>
            <RequestState v-if="!genreOptions.data.value" :loading="genreOptions.loading.value" :error="genreOptions.error.value" @retry="genreOptions.retry" />
            <div v-else class="daily-genres__groups">
              <div v-for="group in groups" :key="group.title" role="group" :aria-label="group.title" class="daily-genres__group">
                <p>{{ group.title }}</p>
                <div class="daily-genres__bubbles">
                  <button v-for="genre in group.genres" :key="genre" class="daily-genre" type="button" :aria-pressed="draft.genres.includes(genre)"
                    :class="{ 'daily-genre--linked': linkedGenres.has(genre) }" :style="{ '--mood-color': linkedGenres.get(genre)?.[0]?.color }"
                    :aria-description="linkedGenres.get(genre)?.map(mood => mood.label).join('、')" @click="toggleGenre(genre)">
                    <Link2 v-if="linkedGenres.has(genre)" :size="13" aria-hidden="true" />{{ genreLabel(genre) }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div v-else-if="step === 2" class="daily-wizard__section daily-rhythm">
          <fieldset class="daily-segments">
            <legend>年代倾向</legend>
            <div class="daily-segments__options">
              <label v-for="era in eras" :key="era.value">
                <input v-model="draft.era" class="sr-only" type="radio" name="daily-era" :value="era.value" />
                <strong>{{ era.title }}</strong><small>{{ era.detail }}</small>
              </label>
            </div>
          </fieldset>
          <fieldset class="daily-segments">
            <legend>片长偏好</legend>
            <div class="daily-segments__options">
              <label v-for="runtime in runtimes" :key="runtime.value">
                <input v-model="draft.runtime" class="sr-only" type="radio" name="daily-runtime" :value="runtime.value" />
                <strong>{{ runtime.title }}</strong><small>{{ runtime.detail }}</small>
              </label>
            </div>
          </fieldset>
          <div class="daily-exploration">
            <div class="daily-exploration__heading">
              <label for="daily-exploration">冷门探索度</label>
              <output for="daily-exploration">{{ draft.exploration }}%</output>
            </div>
            <input id="daily-exploration" v-model.number="draft.exploration" type="range" min="0" max="100" step="5"
              :aria-valuetext="`${draft.exploration}%`" aria-describedby="daily-exploration-range"
              :style="{ '--exploration': draft.exploration + '%' }" />
            <small id="daily-exploration-range"><span>稳妥高分口碑</span><span>小众冷门遗珠</span></small>
          </div>
        </div>

        <div v-else class="daily-wizard__section">
          <div class="daily-anchors__head">
            <div>
              <h3>挑 2–3 部看过且喜欢的电影</h3>
              <p role="status">{{ !firstVisit && !draft.anchors.length ? '可沿用已有观影历史，也可以为今天添加新的定锚影片。'
                : needed ? `再选 ${needed} 部即可构建你的图偏好向量` : `已选 ${draft.anchors.length} 部，可生成图偏好向量` }}</p>
            </div>
            <button type="button" class="button-subtle" :disabled="preview.loading.value || preview.data.value?.next_batch == null || busy"
              @click="batch = preview.data.value?.next_batch ?? 0"><RefreshCw :size="16" aria-hidden="true" /> 换一批</button>
          </div>
          <div v-if="draft.anchors.length" class="daily-chips" aria-label="已选影片">
            <button v-for="film in draft.anchors" :key="film.movie_id" type="button" :disabled="busy" :aria-label="`移除${film.title}`" @click="toggleFilm(film)">{{ film.title }} ×</button>
          </div>
          <p v-if="preview.data.value && preview.data.value.matched_count < 8" class="daily-anchor-note">完全符合的影片较少，已补入可用于定锚的代表作。</p>
          <div v-if="preview.data.value?.candidates.length" class="recommend-seeds" :aria-busy="preview.loading.value">
            <button v-for="film in preview.data.value.candidates" :key="film.movie_id" type="button" class="recommend-seed"
              :disabled="busy || (draft.anchors.length >= 3 && !selectedIds.has(film.movie_id))"
              :aria-pressed="selectedIds.has(film.movie_id)" :aria-label="`选择${film.title}`" @click="toggleFilm(film)">
              <PosterImage :title="film.title" :src="film.poster_url" :alternate="film.alternate_poster_url" size="w185" />
              <span class="recommend-seed__heart"><Check v-if="selectedIds.has(film.movie_id)" :size="15" /><Heart v-else :size="15" /></span>
              <strong>{{ film.title }}</strong>
            </button>
          </div>
          <RequestState v-else :loading="preview.loading.value" :error="preview.error.value" empty="暂时没有可选影片。" @retry="preview.retry" />
        </div>
      </div>

      <div class="daily-wizard__status">
        <div class="daily-live" role="status">
          <span class="daily-live__light" :class="{ 'daily-live__light--pending': preview.loading.value }" aria-hidden="true"></span>
          <template v-if="preview.data.value">
            已匹配 <Transition name="daily-number" mode="out-in"><strong :key="preview.data.value.matched_count">{{ formatCount(preview.data.value.matched_count) }}</strong></Transition> 部候选影片
            <span v-if="preview.data.value.interaction_count">· 结合 {{ formatCount(preview.data.value.interaction_count) }} 部有交互的影片实时重排</span>
            <span v-else>· 用喜欢的电影建立初始偏好</span>
            <button v-if="preview.error.value" type="button" class="text-button" @click="preview.retry">更新失败，重试</button>
          </template>
          <button v-else-if="preview.error.value" type="button" class="text-button" @click="preview.retry">候选统计暂不可用，重试</button>
          <span v-else>正在核对候选影片…</span>
        </div>
        <p v-if="error" class="daily-wizard__error" role="alert">{{ error }}</p>
      </div>
      <footer class="daily-wizard__footer">
        <button v-if="step > 1" type="button" class="button-subtle" :disabled="busy" @click="goTo(step - 1)"><ArrowLeft :size="15" /> 上一步</button>
        <div>
          <button v-if="firstVisit" type="button" class="button-subtle" :disabled="busy" @click="emit('skip')">跳过，直接看精选推荐</button>
          <button v-else type="button" class="button-subtle" :disabled="busy" @click="emit('close')">取消调音</button>
          <button v-if="step < 3" type="button" class="button-primary" :disabled="busy" @click="goTo(step + 1)">下一步 <ArrowRight :size="15" /></button>
          <button v-else type="button" class="button-primary" :disabled="busy || !canGenerate" @click="apply">
            <Sparkles :size="17" /> {{ busy ? '正在应用…' : '生成今日片单' }}
          </button>
        </div>
      </footer>
    </div>
  </dialog>
</template>
