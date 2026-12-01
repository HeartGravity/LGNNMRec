<script setup lang="ts">
const logo = `${import.meta.env.BASE_URL}movie-graph-logo.png`
</script>

<template>
  <span class="brand-icon"><img :src="logo" width="1254" height="1254" alt="" /></span>
</template>

<style scoped>
.brand-icon {
  position: relative;
  display: inline-block;
  flex: none;
  width: var(--brand-size, 36px);
  height: var(--brand-size, 36px);
  vertical-align: middle;
}
.brand-icon img {
  position: absolute;
  top: 50%;
  left: 50%;
  /* The transparent canvas around the artwork is wider than the visible mark. */
  width: 140%;
  height: 140%;
  max-width: none;
  object-fit: contain;
  transform: translate(-50%, -50%);
  filter: drop-shadow(0 0 1px rgb(190 155 255 / 70%));
  pointer-events: none;
}
</style>
