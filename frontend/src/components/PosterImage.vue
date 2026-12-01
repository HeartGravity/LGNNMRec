<script setup lang="ts">
import { Clapperboard } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { usablePoster } from '../catalog'

const props = withDefaults(defineProps<{
  title: string
  src: string | null
  alternate?: string | null
  eager?: boolean
  size?: 'w185' | 'w342'
}>(), { alternate: null, eager: false })

const candidates = computed(() => [...new Set([usablePoster(props.src, props.size), usablePoster(props.alternate, props.size)].filter(Boolean))])
const attempt = ref(0)
const current = computed(() => candidates.value[attempt.value])
const loaded = ref(false)
watch(candidates, () => { attempt.value = 0 })
watch(current, () => { loaded.value = false })
</script>

<template>
  <div class="poster-image" :class="{ 'poster-image--loading': current && !loaded }" :aria-busy="Boolean(current && !loaded)">
    <img
      v-if="current"
      :key="current"
      :src="current"
      :alt="`${title}海报`"
      :loading="eager ? 'eager' : 'lazy'"
      decoding="async"
      width="360"
      height="540"
      @load="loaded = true"
      @error="attempt++"
    />
    <div v-else class="poster-image__placeholder" aria-hidden="true">
      <Clapperboard :size="28" :stroke-width="1.4" />
    </div>
  </div>
</template>
