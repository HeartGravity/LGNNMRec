<script setup lang="ts">
import { ElButton, ElInput } from 'element-plus'
import { UserRound } from 'lucide-vue-next'
import BrandMark from '../components/BrandMark.vue'
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, ApiError, errorMessage } from '../api/client'
import { enterAsGuest, session, useSessionResponse } from '../api/session'
import type { SessionResponse } from '../api/types'

const route = useRoute()
const router = useRouter()
const mode = ref<'login' | 'register'>('login')
const switchingAccount = computed(() => route.query.mode === 'login' || route.query.mode === 'register')
const pending = ref<'guest' | 'form' | null>(null)
const error = ref('')
const form = reactive({ display_name: '', email: '', password: '' })
const next = computed(() => {
  const requested = route.query.next
  return typeof requested === 'string' && requested.startsWith('/') && !requested.startsWith('//')
    && router.resolve(requested).name !== 'account' ? requested : '/'
})

function setMode(value: 'login' | 'register') {
  mode.value = value
  error.value = ''
}

watch(() => route.query.mode, value => setMode(value === 'register' ? 'register' : 'login'), { immediate: true })

async function enter(guest = false) {
  if (pending.value) return
  pending.value = guest ? 'guest' : 'form'
  error.value = ''
  try {
    if (guest) {
      await enterAsGuest()
      await router.replace(next.value)
      return
    }
    const body = {
      email: form.email.trim(),
      password: form.password,
      ...(mode.value === 'register' ? { display_name: form.display_name.trim() } : {}),
    }
    if (mode.value === 'register' && !form.display_name.trim()) {
      error.value = '请输入昵称。'
      return
    }
    const result = await api<SessionResponse>(`/auth/${mode.value}`, { method: 'POST', body })
    useSessionResponse(result)
    form.password = ''
    await router.replace(next.value)
  } catch (cause) {
    error.value = cause instanceof ApiError && cause.status === 401
      ? '邮箱或密码不正确。'
      : cause instanceof ApiError && cause.status === 409
        ? '此邮箱已注册，可以直接登录。'
        : errorMessage(cause)
  } finally {
    pending.value = null
  }
}
</script>

<template>
  <section class="auth-layout">
    <div class="auth-panel">
      <BrandMark class="auth-icon" />
      <template v-if="session.me && !switchingAccount">
        <h1>欢迎，{{ session.me.user.display_name }}</h1>
        <RouterLink class="button-primary" :to="next">继续浏览</RouterLink>
      </template>
      <template v-else>
        <h1>{{ mode === 'login' ? '登录 LGNNMRec' : '创建账号' }}</h1>
        <p class="muted">记录电影偏好，体验个性化推荐。</p>
        <div class="auth-switch" role="group" aria-label="账号操作">
          <button type="button" :class="{ active: mode === 'login' }" :aria-pressed="mode === 'login'" @click="setMode('login')">登录</button>
          <button type="button" :class="{ active: mode === 'register' }" :aria-pressed="mode === 'register'" @click="setMode('register')">注册</button>
        </div>
        <form class="auth-form" @submit.prevent="enter()">
          <label v-if="mode === 'register'" for="account-name">昵称
            <ElInput id="account-name" v-model="form.display_name" placeholder="你的昵称" autocomplete="nickname" maxlength="80" required />
          </label>
          <label for="account-email">邮箱
            <ElInput id="account-email" v-model="form.email" type="email" placeholder="name@example.com" autocomplete="email" required />
          </label>
          <label for="account-password">密码
            <ElInput id="account-password" v-model="form.password" type="password" show-password
              :autocomplete="mode === 'login' ? 'current-password' : 'new-password'"
              :minlength="mode === 'register' ? 8 : 1" maxlength="128"
              :placeholder="mode === 'register' ? '至少 8 个字符' : '输入密码'" required />
          </label>
          <p v-if="error" class="inline-error" role="alert">{{ error }}</p>
          <ElButton type="primary" native-type="submit" :loading="pending === 'form'" :disabled="pending === 'guest'">
            {{ mode === 'login' ? '登录' : '注册并登录' }}
          </ElButton>
        </form>
        <ElButton class="guest-button" :loading="pending === 'guest'" :disabled="pending === 'form'" @click="enter(true)">
          <UserRound :size="16" /> 以访客身份体验
        </ElButton>
      </template>
    </div>
  </section>
</template>
