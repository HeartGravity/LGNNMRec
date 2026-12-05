<script setup lang="ts">
import { duration, type RunAnalysis } from './runTypes'

defineProps<{ analysis: RunAnalysis }>()
</script>

<template>
  <details v-if="analysis.model" class="lab-run-layer-details">
    <summary>{{ analysis.layers.length ? `查看 ${analysis.layers.length} 层种子聚合测量` : '查看模型与嵌入信息' }}</summary>
    <p>{{ analysis.model.layers }} 层 · {{ analysis.model.embedding_dim }} 维 · {{ analysis.model.aggregation === 'mean' ? '均值聚合' : '求和聚合' }} · {{ analysis.model.residual ? '使用残差' : '无残差' }} · FP16 {{ analysis.model.artifact_sha256.slice(0, 12) }}</p>
    <div v-if="analysis.layers.length" class="lab-run-tags">
      <span v-for="layer in analysis.layers" :key="layer.layer">L{{ layer.layer }} · {{ duration(layer.elapsed_ms) }} · 向量范数 {{ layer.vector_norm.toFixed(3) }}</span>
    </div>
  </details>
</template>
