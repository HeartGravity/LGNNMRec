<script setup lang="ts">
import { ChartNoAxesCombined, Clapperboard, Database, FlaskConical, Network } from 'lucide-vue-next'
import { defineAsyncComponent, onBeforeUnmount, ref } from 'vue'
import BenchmarkPanel from './BenchmarkPanel.vue'

const InferencePanel = defineAsyncComponent(() => import('./InferencePanel.vue'))
const initial = () => location.hash === '#inference' ? 'inference' : 'evaluation'
const active = ref(initial())
const openedInference = ref(active.value === 'inference')
const portal = import.meta.env.BASE_URL

function showSection() {
  active.value = initial()
  if (active.value === 'inference') openedInference.value = true
  window.scrollTo({ top: 0 })
}

window.addEventListener('hashchange', showSection)
onBeforeUnmount(() => window.removeEventListener('hashchange', showSection))
</script>

<template>
  <header class="lab-header">
    <div class="lab-frame lab-header__inner">
      <a class="wordmark" :href="portal" aria-label="LightGNN 电影门户">
        <span class="brand-icon"><Clapperboard :size="21" :stroke-width="2.1" /></span>
        <span>Light<span class="wordmark-accent">GNN</span></span>
      </a>
      <nav class="lab-nav" aria-label="实验室导航">
        <a href="#evaluation" :aria-current="active === 'evaluation' ? 'page' : undefined"><ChartNoAxesCombined :size="16" /> 模型测评</a>
        <a href="#inference" :aria-current="active === 'inference' ? 'page' : undefined"><Network :size="16" /> 在线推理</a>
      </nav>
      <a class="lab-portal-link button-subtle" :href="portal"><Clapperboard :size="16" /> 电影门户</a>
    </div>
  </header>

  <main class="lab-frame lab-main">
    <div class="lab-heading">
      <div class="lab-heading__copy">
        <span class="lab-heading__mark"><FlaskConical :size="25" :stroke-width="1.8" /></span>
        <div>
          <h1>算法实验室</h1>
          <p>对照模型精度与资源开销，查看推荐结果如何生成。</p>
        </div>
      </div>
      <span class="lab-dataset"><Database :size="15" /> MovieLens-20M</span>
    </div>
    <BenchmarkPanel v-show="active === 'evaluation'" />
    <InferencePanel v-if="openedInference" v-show="active === 'inference'" />
  </main>
</template>
