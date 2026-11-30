<script setup lang="ts">
import { Clapperboard } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import { usablePoster } from '../catalog'

const props = withDefaults(defineProps<{
  title: string
  src: string | null
  alternate?: string | null
  eager?: boolean
}>(), { alternate: null, eager: false })

const candidates = computed(() => [...new Set([usablePoster(props.src), usablePoster(props.alternate)].filter(Boolean))])
const attempt = ref(0)
watch(candidates, () => { attempt.value = 0 })
</script>

<template>
  <div class="poster-image">
    <img
      v-if="candidates[attempt]"
      :key="candidates[attempt]"
      :src="candidates[attempt]"
      :alt="`${title}海报`"
      :loading="eager ? 'eager' : 'lazy'"
      decoding="async"
      width="360"
      height="540"
      @error="attempt++"
    />
    <div v-else class="poster-image__placeholder" aria-hidden="true">
      <Clapperboard :size="28" :stroke-width="1.4" />
    </div>
  </div>
</template>
