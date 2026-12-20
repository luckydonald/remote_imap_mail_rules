<script setup lang="ts">
/** `Rule ▾`: start a rule from the open mail, or add one of its values to a rule that exists, at any place of it. */
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import type { MailContext } from '@/model/fill-from-mail'
import { useMailRules } from '@/model/mail-rules'
import { useStore } from '@/model/store'
import { useMenu } from '@/model/menu'
import { locationOfView } from '@/router'
import MailPreview from './MailPreview.vue'
import RuleInsertForm from './RuleInsertForm.vue'

const props = defineProps<{ context: MailContext }>()
const store = useStore()
const router = useRouter()
const { newRuleFromMail } = useMailRules()

const root = ref<HTMLElement | null>(null)
const open = useMenu('rule', root)
const dialog = ref(false)

/** Makes the open mail the editor's example, without touching a rule. */
function selectExample(): void {
  open.value = false
  store.fillDetached = false
  void router.push(locationOfView(store.view))
}

function newRule(): void {
  open.value = false
  newRuleFromMail(props.context)
}
</script>

<template>
  <div ref="root" class="menu">
    <button
      type="button"
      class="ghost"
      aria-haspopup="menu"
      :aria-expanded="open"
      @click="open = !open"
    >
      Rule ▾
    </button>
    <div v-if="open" class="menu-pop end" role="menu">
      <button type="button" role="menuitem" @click="selectExample">Select as example mail</button>
      <button type="button" role="menuitem" @click="newRule">New rule from this mail</button>
      <button
        type="button"
        role="menuitem"
        :disabled="store.file.rules.length === 0"
        @click="((dialog = true), (open = false))"
      >
        Add to existing rule …
      </button>
      <button
        type="button"
        role="menuitem"
        :disabled="store.file.rules.length === 0"
        @click="((store.checkDialog = { rule: null }), (open = false))"
      >
        Check rules …
      </button>
    </div>
    <!-- Out of the scrolling panes: Safari on an iPad clips a fixed dialog to the pane that holds it. -->
    <Teleport to="body">
      <div v-if="dialog" class="modal-backdrop" @click.self="dialog = false">
        <div
          class="modal modal-wide add-to-rule-dialog"
          role="dialog"
          aria-modal="true"
          aria-label="Add to a rule"
        >
          <header class="modal-head">
            <button type="button" class="ghost back" @click="dialog = false">‹ Back</button>
            <h3>Add to a rule</h3>
          </header>
          <MailPreview :detail="context.detail" />
          <RuleInsertForm :context="context" />
          <footer>
            <button type="button" class="ghost" @click="dialog = false">Cancel</button>
          </footer>
        </div>
      </div>
    </Teleport>
  </div>
</template>
