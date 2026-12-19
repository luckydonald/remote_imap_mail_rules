<script setup lang="ts">
/** Below the example mail: what this rule would do with it, worked out while editing. */
import { computed, onUnmounted } from 'vue'
import { verdictText } from '@/model/check-text'
import { useStore } from '@/model/store'

const props = defineProps<{ index: number }>()
const store = useStore()
onUnmounted(store.showCheck())

const check = computed(() => store.checkResult?.rules[props.index])
</script>

<template>
  <div class="check-bar" :class="check?.verdict ?? 'unknown'">
    <template v-if="store.fillContext">
      <span v-if="store.checkError" class="check-text error">
        {{ store.checkError }}
        <button type="button" class="ghost" @click="store.retryCheck()">Try again</button>
      </span>
      <span v-else class="check-text" role="status">{{
        check ? verdictText(check) : 'The rule check needs the server.'
      }}</span>
      <button v-if="check" type="button" class="ghost" @click="store.checkDialog = { rule: index }">
        Details
      </button>
    </template>
    <button v-else type="button" class="ghost" @click="store.panelOpen = true">
      Check against a mail…
    </button>
  </div>
</template>
