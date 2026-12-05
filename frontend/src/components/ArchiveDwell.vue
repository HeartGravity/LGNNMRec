<script setup lang="ts">
import { ElRate } from 'element-plus'
import { BookmarkCheck, Clock3, Star } from 'lucide-vue-next'
import { nextTick, ref } from 'vue'
import { useRoute } from 'vue-router'
import type { ArchiveDwellFilm } from '../api/archive'
import { errorMessage } from '../api/client'
import { changePreference } from '../api/preferences'
import { accountContext } from '../api/session'
import { movieLocation } from '../movieLocation'
import PosterImage from './PosterImage.vue'
import { vArchiveReveal } from './archiveMotion'

defineProps<{ items: ArchiveDwellFilm[] }>()
const route = useRoute()
const title = ref<HTMLElement>()
const editing = ref<number | null>(null)
const pending = ref<number | null>(null)
const score = ref(0)
const watched = ref(new Set<number>())
const notice = ref('')
const error = ref('')

function duration(seconds: number) {
  const minutes = Math.floor(seconds / 60)
  return minutes ? `${minutes} 分 ${seconds % 60} 秒` : `${seconds} 秒`
}

async function startRating(id: number) {
  editing.value = editing.value === id ? null : id
  score.value = 0
  notice.value = ''
  error.value = ''
  if (!editing.value) return
  await nextTick()
  document.querySelector<HTMLElement>(`#archive-rate-${id} [role="slider"]`)?.focus({ preventScroll: true })
}

async function save(item: ArchiveDwellFilm, action: 'rate' | 'watch') {
  if (pending.value !== null || (action === 'rate' && !score.value)) return
  const id = item.movie.movie_id
  const context = accountContext.value
  const rating = score.value
  pending.value = id
  notice.value = ''
  error.value = ''
  try {
    await changePreference(id, () => action === 'watch' ? { watched: true } : { rating })
    if (accountContext.value !== context) return
    if (action === 'watch') watched.value.add(id)
    else {
      editing.value = null
      title.value?.focus({ preventScroll: true })
    }
    notice.value = action === 'watch' ? `《${item.movie.title}》已标记为看过。` : `已为《${item.movie.title}》保存 ${rating.toFixed(1)} 星。`
  } catch (cause) {
    if (context === accountContext.value) error.value = errorMessage(cause, '暂时无法保存观影反馈，请重试。')
  } finally {
    if (context === accountContext.value) pending.value = null
  }
}
</script>

<template>
  <section v-archive-reveal class="archive-dwell surface" aria-labelledby="archive-dwell-title">
    <h3 id="archive-dwell-title" ref="title" tabindex="-1"><Clock3 :size="18" aria-hidden="true" /> 曾在片单前驻足</h3>
    <p class="muted">这些影片曾让你在详情页累计停留至少 30 秒。看过的话，可以在这里留下评分。</p>
    <p v-if="notice" class="inline-success" role="status">{{ notice }}</p>
    <p v-if="error" class="inline-error" role="alert">{{ error }}</p>
    <ul v-if="items.length" class="archive-dwell__list">
      <li v-for="item in items" :key="item.movie.movie_id">
        <RouterLink class="archive-dwell__film" :to="movieLocation(route, item.movie.movie_id)">
          <PosterImage :title="item.movie.title" :src="item.movie.poster_url" :alternate="item.movie.alternate_poster_url" size="w185" />
          <span><strong>{{ item.movie.title }}</strong><small>停留 {{ duration(item.dwell_seconds) }} · {{ item.view_count }} 次浏览</small></span>
        </RouterLink>
        <div class="archive-dwell__actions">
          <button type="button" :disabled="pending !== null" :aria-expanded="editing === item.movie.movie_id"
            :aria-label="`快速评分 · ${item.movie.title}`" :aria-controls="`archive-rate-${item.movie.movie_id}`" @click="startRating(item.movie.movie_id)">
            <Star :size="14" aria-hidden="true" /> 快速评分
          </button>
          <span v-if="item.watched || watched.has(item.movie.movie_id)" class="archive-dwell__watched"><BookmarkCheck :size="14" aria-hidden="true" /> 已看</span>
          <button v-else type="button" :disabled="pending !== null" :aria-label="`标记已看 · ${item.movie.title}`" @click="save(item, 'watch')">
            <BookmarkCheck :size="14" aria-hidden="true" /> 标记已看
          </button>
        </div>
        <div v-if="editing === item.movie.movie_id" :id="`archive-rate-${item.movie.movie_id}`" class="archive-dwell__rating">
          <ElRate v-model="score" allow-half :disabled="pending !== null" :aria-label="`为${item.movie.title}评分`"
            :colors="['var(--rating)', 'var(--rating)', 'var(--rating)']" />
          <button type="button" class="text-button" :disabled="!score || pending !== null" @click="save(item, 'rate')">保存评分</button>
        </div>
      </li>
    </ul>
    <p v-else class="archive-empty">暂无符合停留时长的未评分影片。</p>
  </section>
</template>
