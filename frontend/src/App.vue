<script setup lang="ts">
import { ElButton, ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'
import { ChevronDown, FlaskConical, UserRound } from 'lucide-vue-next'
import { ref, computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorMessage } from './api/client'
import { restoreSession, saveGenres, session, signOut, switchPersona } from './api/session'
import type { Persona } from './api/types'
import { genreLabel } from './catalog'
import { useRequest } from './composables/useRequest'
import RequestState from './components/RequestState.vue'
import BrandMark from './components/BrandMark.vue'
import MovieSearch from './components/MovieSearch.vue'
import { labUrl } from './router'

const route = useRoute()
const router = useRouter()
const home = computed(() => route.name === 'home')
const dialog = ref<'persona' | 'genres' | null>(null)
const dialogOpen = computed({ get: () => dialog.value !== null, set: (open: boolean) => { if (!open) dialog.value = null } })
const selectedGenres = ref<string[]>([])
const saving = ref(false)
const actionError = ref('')
const selectedPersona = computed(() => session.me?.persona?.app_user_id ?? null)
const choices = useRequest(() => dialog.value, async (signal) => {
  if (dialog.value === 'persona') return { personas: await api<Persona[]>('/personas', { signal }), genres: [] }
  if (dialog.value === 'genres') return { personas: [], genres: await api<string[]>('/movies/genres', { signal }) }
  return null
})

const links = [
  { name: 'home', label: '首页' },
  { name: 'catalog', label: '浏览电影库' },
  { name: 'recommendations', label: '为你推荐' },
  { name: 'history', label: '浏览历史' },
]

watch(() => session.me, (me) => { if (!me) dialog.value = null })

async function handleAccount(command: string) {
  actionError.value = ''
  if (command === 'persona') dialog.value = 'persona'
  if (command === 'genres') {
    selectedGenres.value = [...(session.me?.user.preferred_genres ?? [])]
    dialog.value = 'genres'
  }
  if (command === 'logout') {
    try {
      await signOut()
      if (!home.value) await router.push({ name: 'home' })
    } catch (error) {
      actionError.value = errorMessage(error, '退出失败，请重试。')
    }
  }
}

async function saveChoice(choice: () => Promise<void>) {
  saving.value = true
  actionError.value = ''
  try {
    await choice()
    dialog.value = null
  } catch (error) {
    actionError.value = errorMessage(error, '保存失败，请重试。')
  } finally {
    saving.value = false
  }
}

function toggleGenre(genre: string) {
  selectedGenres.value = selectedGenres.value.includes(genre)
    ? selectedGenres.value.filter((item) => item !== genre)
    : [...selectedGenres.value, genre]
}

function focusSearch(event: KeyboardEvent) {
  if (event.target instanceof Element && event.target.closest('[role="dialog"]')) return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
    event.preventDefault()
    document.getElementById('movie-search')?.focus()
  }
}
onMounted(() => {
  restoreSession()
  window.addEventListener('keydown', focusSearch)
})
onBeforeUnmount(() => window.removeEventListener('keydown', focusSearch))
</script>

<template>
  <header class="site-header" :class="{ 'site-header--home': home }">
    <div class="app-frame header-inner">
      <RouterLink class="wordmark" :to="{ name: 'home' }" aria-label="LGNNMRec 首页">
        <BrandMark />
        <span>LGNN<span class="wordmark-accent">MRec</span></span>
      </RouterLink>

      <nav class="site-nav" aria-label="主导航">
        <RouterLink
          v-for="link in links" :key="link.name" :to="{ name: link.name }"
          :class="{ 'nav-active': route.name === link.name || (link.name === 'catalog' && route.name === 'movie') }"
        >
          <span>{{ link.label }}</span>
        </RouterLink>
      </nav>

      <div class="header-actions">
        <MovieSearch v-if="!home" />
        <a class="lab-entry" :href="labUrl"><FlaskConical :size="16" aria-hidden="true" /><span>算法实验室</span></a>
        <ElDropdown v-if="session.me" trigger="click" @command="handleAccount">
          <button class="account-menu" type="button" aria-label="账号菜单">
            <span class="avatar">{{ session.me.user.display_name.slice(0, 1) }}</span>
            <span class="account-menu__text">{{ session.me.persona?.display_name || session.me.user.display_name }}</span>
            <ChevronDown :size="13" />
          </button>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem command="persona">切换体验档案</ElDropdownItem>
              <ElDropdownItem command="genres">题材偏好</ElDropdownItem>
              <ElDropdownItem command="logout" divided>退出登录</ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
        <RouterLink v-else-if="!home && route.name !== 'account'" class="header-login" :to="{ name: 'account', query: { next: route.fullPath } }">
          <UserRound :size="15" />
          <span>登录</span>
        </RouterLink>
      </div>
    </div>
  </header>

  <main class="main-frame" :class="{ 'app-frame': !home }">
    <p v-if="actionError && !dialog" class="inline-error global-error" role="alert">{{ actionError }}</p>
    <RouterView v-slot="{ Component }">
      <KeepAlive include="HomeView"><component :is="Component" /></KeepAlive>
    </RouterView>
  </main>
  <footer class="app-frame site-footer">
    <span>LGNNMRec</span>
    <span>电影数据来自 MovieLens 与 TMDB 等来源</span>
  </footer>

  <ElDialog v-model="dialogOpen" :title="dialog === 'persona' ? '切换体验档案' : '选择题材偏好'" width="min(90vw, 520px)">
    <RequestState v-if="choices.loading.value || choices.error.value" :loading="choices.loading.value" :error="choices.error.value" @retry="choices.retry" />
    <template v-else-if="dialog === 'persona'">
      <p class="muted dialog-copy">体验档案使用 MovieLens 历史，你添加的反馈保存在当前访问者的档案中。</p>
      <div class="persona-list">
        <button :disabled="saving" type="button" :class="{ selected: selectedPersona === null }" @click="saveChoice(() => switchPersona(null))">
          <strong>{{ session.me?.user.display_name }}</strong><span>本人档案</span>
        </button>
        <button
          v-for="persona in choices.data.value?.personas" :key="persona.app_user_id" :disabled="saving"
          type="button" :class="{ selected: selectedPersona === persona.app_user_id }"
          @click="saveChoice(() => switchPersona(persona.app_user_id))"
        >
          <strong>{{ persona.display_name }}</strong>
          <span>{{ persona.persona_desc || `MovieLens 用户 ${persona.movielens_user_id}` }}</span>
        </button>
      </div>
    </template>
    <template v-else-if="dialog === 'genres'">
      <p class="muted dialog-copy">题材偏好用于新用户的初始推荐。</p>
      <div class="filter-pills">
        <button
          v-for="genre in choices.data.value?.genres" :key="genre" type="button" class="filter-pill"
          :class="{ active: selectedGenres.includes(genre) }" :aria-pressed="selectedGenres.includes(genre)"
          @click="toggleGenre(genre)"
        >{{ genreLabel(genre) }}</button>
      </div>
      <div class="dialog-actions"><ElButton type="primary" :loading="saving" @click="saveChoice(() => saveGenres(selectedGenres))">保存偏好</ElButton></div>
    </template>
    <p v-if="actionError" class="inline-error" role="alert">{{ actionError }}</p>
  </ElDialog>
</template>
