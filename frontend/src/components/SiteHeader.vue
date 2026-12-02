<script setup lang="ts">
import { RouterLink } from 'vue-router'
import BrandMark from './BrandMark.vue'
import '../navbar.css'

defineProps<{ navLabel: string; portalHref?: string }>()
</script>

<template>
  <header class="site-header glass-header">
    <div class="header-inner">
      <component :is="portalHref ? 'a' : RouterLink"
        v-bind="portalHref ? { href: portalHref } : { to: { name: 'home' } }"
        class="wordmark" aria-label="LGNNMRec 首页">
        <BrandMark />
        <span class="wordmark-name">LGNN<span class="wordmark-accent">MRec</span></span>
      </component>
      <nav class="site-nav" :aria-label="navLabel"><slot /></nav>
      <div class="header-actions"><slot name="actions" /></div>
    </div>
  </header>
</template>
