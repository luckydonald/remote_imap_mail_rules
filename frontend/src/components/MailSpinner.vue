<script setup lang="ts">
/** A dancing emoji (default the mail) with a label (default "Loading…"), shown while something is being fetched. */
withDefaults(defineProps<{ label?: string; icon?: string }>(), { label: 'Loading…', icon: '📧' })
</script>

<template>
  <p class="mail-spinner" role="status">
    <span class="dancer" aria-hidden="true">{{ icon }}</span>
    <span>{{ label }}</span>
  </p>
</template>
