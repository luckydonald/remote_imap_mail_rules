<script setup lang="ts">
import { watch } from 'vue'
import { PAGE_SIZES } from '@/model/offline/cache'
import { personLabel, shortDate } from '@/model/mail-format'
import { useStore } from '@/model/store'
import MailSpinner from './MailSpinner.vue'

const store = useStore()
// Also after a reload: a 502 may have shrunk the folder's page size meanwhile.
watch(
  () => [store.accountId, store.folder, store.reloading, store.loading],
  store.refreshPageSize,
  {
    immediate: true,
  },
)

function pick(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  store.setPageSize(value === '' ? null : Number(value))
}
</script>

<template>
  <section class="mail-list" aria-label="Messages">
    <header class="pane-head">
      <button type="button" class="ghost back" @click="store.back()">‹ Folders</button>
      <strong>{{ store.currentFolder?.display_name ?? '' }}</strong>
      <span class="muted">{{ store.total }} messages</span>
      <select
        class="page-size"
        aria-label="Mails per page of this folder"
        title="Mails per page of this folder"
        :value="store.ownPageSize ?? ''"
        @change="pick"
      >
        <option value="">Default</option>
        <option v-for="size in PAGE_SIZES" :key="size" :value="size">{{ size }}</option>
        <option
          v-if="store.ownPageSize !== null && !PAGE_SIZES.includes(store.ownPageSize)"
          :value="store.ownPageSize"
        >
          {{ store.ownPageSize }}
        </option>
      </select>
      <button
        type="button"
        class="ghost reload"
        aria-label="Reload messages"
        title="Reload messages"
        :disabled="store.loading"
        @click="store.reloadMessages()"
      >
        ↻
      </button>
    </header>
    <MailSpinner v-if="store.reloading" label="Reloading…" />
    <p v-if="store.listError" class="message error" role="alert">{{ store.listError }}</p>
    <ul>
      <li v-for="mail in store.messages" :key="mail.uid">
        <button
          type="button"
          class="row-mail"
          :class="{ active: mail.uid === store.selectedUid, unread: !mail.seen }"
          @click="store.openMessage(mail.uid)"
        >
          <span class="dot" :title="mail.seen ? 'Read' : 'Unread'" />
          <span class="from">{{ personLabel(mail.sender) }}</span>
          <span class="when">{{ shortDate(mail.date) }}</span>
          <span
            v-if="store.cachedUids.has(mail.uid)"
            class="cached"
            title="Available offline"
            aria-label="Available offline"
            >⬇</span
          >
          <span class="subject">
            <span class="subject-text">
              <span v-if="mail.flagged" aria-label="Flagged">🚩 </span
              >{{ mail.subject || '(no subject)' }}
            </span>
            <span v-if="mail.has_attachments" aria-label="Has attachments">📎</span>
          </span>
        </button>
      </li>
    </ul>
    <p v-if="!store.loading && store.messages.length === 0 && !store.listError" class="hint">
      No messages.
    </p>
    <MailSpinner v-if="store.loading && !store.reloading" />
    <button
      v-else-if="store.hasMore && !store.loading"
      type="button"
      class="ghost more"
      @click="store.loadMore()"
    >
      Load older messages
    </button>
  </section>
</template>
