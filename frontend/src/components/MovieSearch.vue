<script setup lang="ts">
import { Search } from 'lucide-vue-next'
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

defineProps<{ prominent?: boolean }>()
const route = useRoute()
const router = useRouter()
const term = ref('')
watch(() => route.query.q, q => { term.value = typeof q === 'string' ? q : '' }, { immediate: true })

function submit() {
  const q = term.value.trim()
  router.push({ name: 'catalog', query: q ? { q } : {} })
}
</script>

<template>
  <form :class="prominent ? 'hero-search' : 'header-search'" role="search" aria-label="搜索电影" @submit.prevent="submit">
    <Search aria-hidden="true" :size="prominent ? 22 : 17" />
    <input id="movie-search" v-model="term" type="search" maxlength="120" aria-label="搜索片名" aria-keyshortcuts="Control+k Meta+k"
      :placeholder="prominent ? '输入中文或英文片名…' : '搜索电影…'" />
    <button v-if="prominent" type="submit">搜索电影</button>
    <button v-else type="submit" aria-label="提交搜索"><span aria-hidden="true">搜索</span></button>
  </form>
</template>
