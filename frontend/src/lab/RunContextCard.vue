<script setup lang="ts">
import { eras, runtimes } from '../api/daily'
import { genreLabel } from '../catalog'
import type { RunContext } from './runTypes'

defineProps<{ context: RunContext }>()
</script>

<template>
  <article class="lab-card lab-run-context">
    <h3>当次输入</h3>
    <div class="lab-run-tags">
      <span>{{ context.indexed_user ? 'MovieLens 索引用户' : '门户观影账号' }}</span>
      <span>{{ eras.find(item => item.value === context.mood.era)?.chip || '不限年代' }}</span>
      <span>{{ runtimes.find(item => item.value === context.mood.runtime)?.chip || '不限片长' }}</span>
      <span>探索度 {{ context.mood.exploration }}%</span>
    </div>
    <p>{{ context.mood.genres.length ? context.mood.genres.map(genreLabel).join('、') : '不限题材' }} · 模型排除 {{ context.excluded_count }} 部已交互影片</p>
    <dl class="lab-run-inputs">
      <dt>偏好锚点 <small>{{ context.anchors.length }} 部</small></dt>
      <dd>{{ context.anchors.map(film => film.title).join('、') || '暂无偏好锚点' }}</dd>
      <dt>历史参考 <small>{{ context.history.length }} 部</small></dt>
      <dd v-if="!context.history.length">暂无历史参考影片</dd>
      <dd v-else>
        {{ context.history.slice(0, 5).map(film => film.title).join('、') }}
        <details v-if="context.history.length > 5"><summary>查看其余 {{ context.history.length - 5 }} 部</summary>{{ context.history.slice(5).map(film => film.title).join('、') }}</details>
      </dd>
    </dl>
  </article>
</template>
