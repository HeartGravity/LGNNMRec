<script setup lang="ts">
import { ElButton, ElDialog, ElDropdown, ElDropdownItem, ElDropdownMenu } from 'element-plus'
import { ChevronDown, Check, UserRound } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorMessage } from '../api/client'
import { enterAsGuest, enterPersona, saveOnboarding, session, signOut, switchPersona } from '../api/session'
import type { Persona } from '../api/types'
import { genreLabel } from '../catalog'
import { useRequest } from '../composables/useRequest'
import RequestState from './RequestState.vue'

const emit = defineEmits<{ error: [message: string] }>()
const route = useRoute()
const router = useRouter()
const pending = ref(false)
const requested = ref(false)
const genreDialog = ref(false)
const selectedGenres = ref<string[]>([])
const genreError = ref('')
const personas = useRequest(() => requested.value, signal => requested.value
  ? api<Persona[]>('/personas', { signal }) : Promise.resolve(null))
const genres = useRequest(() => genreDialog.value, signal => genreDialog.value
  ? api<string[]>('/movies/genres', { signal }) : Promise.resolve(null))

const self = computed(() => session.me?.user)
const persona = computed(() => session.me?.persona)
const name = computed(() => persona.value?.display_name || self.value?.display_name || '登录 / 注册')
const tag = computed(() => persona.value
  ? persona.value.persona_tag || 'MovieLens 档案'
  : self.value?.account_type === 'registered' ? '个人账号' : self.value ? '访客身份' : '')

function loadPersonas(visible: boolean) {
  if (visible) requested.value = true
}

async function change(command: string | number) {
  if (pending.value) return
  emit('error', '')
  if (command === 'retry') {
    personas.retry()
    return
  }
  if (command === 'genres') {
    selectedGenres.value = [...(self.value?.preferred_genres ?? [])]
    genreError.value = ''
    genreDialog.value = true
    return
  }
  pending.value = true
  try {
    if (command === 'login' || command === 'register') {
      const next = route.name === 'account' ? route.query.next : route.fullPath
      await router.push({ name: 'account', query: { mode: command, next } })
    } else if (command === 'guest') {
      await enterAsGuest()
    } else if (command === 'self') {
      await switchPersona(null)
    } else if (command === 'logout') {
      await signOut()
      await router.push({ name: 'home' })
    } else if (typeof command === 'number' && command !== persona.value?.app_user_id) {
      await enterPersona(command)
    }
  } catch (cause) {
    emit('error', errorMessage(cause, '身份切换失败，请重试。'))
  } finally {
    pending.value = false
  }
}

function toggleGenre(genre: string) {
  selectedGenres.value = selectedGenres.value.includes(genre)
    ? selectedGenres.value.filter(item => item !== genre)
    : [...selectedGenres.value, genre]
}

async function saveGenresChoice() {
  if (pending.value) return
  pending.value = true
  genreError.value = ''
  try {
    await saveOnboarding(selectedGenres.value)
    genreDialog.value = false
  } catch (cause) {
    genreError.value = errorMessage(cause, '保存失败，请重试。')
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <ElDropdown trigger="click" placement="bottom-end" popper-class="identity-popover" :disabled="pending || session.restoring"
    @visible-change="loadPersonas" @command="change">
    <button type="button" class="identity-trigger" :disabled="pending || session.restoring"
      :title="`身份切换 · ${name}${tag ? ' · ' + tag : ''}`"
      :aria-label="`身份切换 · ${name}${tag ? ' · ' + tag : ''}`">
      <span class="identity-avatar" aria-hidden="true">
        <UserRound v-if="!self" :size="15" />
        <template v-else>{{ Array.from(name)[0] }}</template>
      </span>
      <span class="identity-label">
        <strong>{{ session.restoring ? '读取身份' : name }}</strong>
        <small v-if="tag">{{ tag }}</small>
      </span>
      <ChevronDown :size="13" class="identity-chevron" aria-hidden="true" />
    </button>

    <template #dropdown>
      <ElDropdownMenu aria-label="切换观影身份">
        <ElDropdownItem v-if="self" disabled class="identity-current">
          <span><strong>{{ name }}</strong><small>{{ tag }}</small></span>
        </ElDropdownItem>
        <ElDropdownItem v-if="!self || self.account_type === 'guest'" command="login">登录账号</ElDropdownItem>
        <ElDropdownItem v-if="!self || self.account_type === 'guest'" command="register">注册账号</ElDropdownItem>
        <ElDropdownItem v-if="!self || self.account_type !== 'guest'" command="guest">以访客身份体验</ElDropdownItem>
        <ElDropdownItem v-if="persona" command="self">返回{{ self?.account_type === 'guest' ? '访客身份' : '本人档案' }}</ElDropdownItem>
        <ElDropdownItem disabled divided class="identity-heading">MovieLens 预设影迷</ElDropdownItem>
        <ElDropdownItem v-if="personas.loading.value" disabled>正在读取预设影迷…</ElDropdownItem>
        <ElDropdownItem v-else-if="personas.error.value" command="retry">预设读取失败，重新加载</ElDropdownItem>
        <ElDropdownItem v-else-if="!personas.data.value?.length" disabled>暂无预设影迷</ElDropdownItem>
        <ElDropdownItem v-for="option in personas.data.value" :key="option.app_user_id" :command="option.app_user_id"
          :disabled="option.app_user_id === persona?.app_user_id" class="identity-persona">
          <span><strong>{{ option.display_name }}</strong><small v-if="option.persona_tag">{{ option.persona_tag }}</small></span>
          <Check v-if="option.app_user_id === persona?.app_user_id" :size="16" aria-label="当前档案" />
        </ElDropdownItem>
        <ElDropdownItem v-if="self" divided command="genres">题材偏好</ElDropdownItem>
        <ElDropdownItem v-if="self" command="logout">{{ self.account_type === 'guest' ? '结束访客会话' : '退出登录' }}</ElDropdownItem>
      </ElDropdownMenu>
    </template>
  </ElDropdown>

  <ElDialog v-model="genreDialog" title="选择题材偏好" width="min(90vw, 520px)">
    <RequestState v-if="genres.loading.value || genres.error.value" :loading="genres.loading.value" :error="genres.error.value" @retry="genres.retry" />
    <template v-else>
      <p class="muted dialog-copy">题材偏好用于新用户的初始推荐。</p>
      <div class="filter-pills">
        <button v-for="genre in genres.data.value" :key="genre" type="button" class="filter-pill"
          :class="{ active: selectedGenres.includes(genre) }" :aria-pressed="selectedGenres.includes(genre)"
          @click="toggleGenre(genre)">{{ genreLabel(genre) }}</button>
      </div>
      <div class="dialog-actions"><ElButton type="primary" :loading="pending" @click="saveGenresChoice">保存偏好</ElButton></div>
    </template>
    <p v-if="genreError" class="inline-error" role="alert">{{ genreError }}</p>
  </ElDialog>
</template>
