<script setup lang="ts">
/** The rule check of the open mail: every rule with its verdict, then one rule's tree. */
import { computed, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { verdictLabel, verdictText } from '@/model/check-text'
import { describeStep } from '@/model/dry-run'
import { useStore } from '@/model/store'
import { locationOfView } from '@/router'
import MailPreview from './MailPreview.vue'
import RuleCheckNode from './RuleCheckNode.vue'

const store = useStore()
const router = useRouter()
onUnmounted(store.showCheck())

const checks = computed(() => store.checkResult?.rules ?? [])
const picked = computed(() => {
  const index = store.checkDialog?.rule
  return index === null || index === undefined ? undefined : checks.value[index]
})

function close(): void {
  store.checkDialog = null
}

function openRule(index: number): void {
  close()
  store.fillDetached = false
  store.view = { kind: 'rule', index }
  void router.push(locationOfView(store.view))
}
</script>

<template>
  <div class="modal-backdrop" @click.self="close" @keydown.esc="close">
    <div
      class="modal modal-wide rule-check-dialog"
      role="dialog"
      aria-modal="true"
      aria-label="Rule check"
    >
      <header class="modal-head">
        <button type="button" class="ghost back" @click="close">‹ Back</button>
        <h3>Rule check</h3>
      </header>
      <MailPreview v-if="store.context" :detail="store.context.detail" />
      <p v-if="store.checkError" class="message error">
        {{ store.checkError }}
        <button type="button" class="ghost" @click="store.retryCheck()">Try again</button>
      </p>
      <p v-if="!store.checkResult" class="hint">
        The rule check needs an open mail and the server.
      </p>
      <template v-else-if="picked">
        <button
          type="button"
          class="ghost back-to-rules"
          @click="store.checkDialog = { rule: null }"
        >
          ‹ All rules
        </button>
        <h4 class="check-title">{{ picked.name || '(unnamed)' }}</h4>
        <p class="check-verdict" :class="picked.verdict ?? 'unknown'">{{ verdictText(picked) }}</p>
        <p v-if="picked.changedBy.length" class="hint">
          Checked with the flags as changed by {{ picked.changedBy.join(', ') }}.
        </p>
        <RuleCheckNode
          :node="picked.tree"
          :states="picked.states"
          :flags="picked.flags"
          :deciding="true"
        />
        <template v-if="picked.steps.length">
          <h4>Then</h4>
          <ul>
            <li v-for="(step, i) in picked.steps" :key="i">{{ describeStep(step) }}</li>
          </ul>
          <p v-if="!store.actionsEnabled" class="hint">
            The server is currently not applying rules (ACTIONS_ENABLED is off).
          </p>
        </template>
      </template>
      <ul v-else class="check-rules">
        <li v-for="check in checks" :key="check.index">
          <button
            type="button"
            class="ghost"
            :class="{ acts: check.verdict === 'acts' }"
            @click="store.checkDialog = { rule: check.index }"
          >
            <span class="name">{{ check.name || '(unnamed)' }}</span>
            <span class="badge" :class="check.verdict ?? 'unknown'">{{
              verdictLabel(check.verdict)
            }}</span>
          </button>
        </li>
      </ul>
      <footer>
        <button v-if="picked" type="button" class="ghost" @click="openRule(picked.index)">
          Open rule
        </button>
        <button type="button" class="ghost" @click="close">Close</button>
      </footer>
    </div>
  </div>
</template>
