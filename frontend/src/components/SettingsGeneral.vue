<script setup lang="ts">
/** How this browser shows mails (kept in localStorage) and the admin's settings kept on the server: automatic read and the offline cache. */
import { onMounted, ref } from 'vue'
import {
  PAGE_SIZES,
  reducedPageSizes,
  resetPageSizes,
  type ReducedPageSize,
} from '@/model/offline/cache'
import { useStore } from '@/model/store'
import McpTokens from './McpTokens.vue'
import OnlineOnly from './OnlineOnly.vue'
import SegmentedToggle from './SegmentedToggle.vue'

const store = useStore()
const reduced = ref<ReducedPageSize[]>([])
const resetTarget = ref('')

async function loadReduced(): Promise<void> {
  reduced.value = await reducedPageSizes()
  resetTarget.value = ''
}

async function resetSizes(): Promise<void> {
  await resetPageSizes(resetTarget.value || undefined)
  await loadReduced()
}

function accountName(id: string): string {
  return store.accounts.find((a) => a.id === id)?.name ?? id
}

onMounted(loadReduced)
</script>

<template>
  <main class="settings-view">
    <h2>Mail view</h2>
    <section>
      <h3>Show mails as</h3>
      <SegmentedToggle
        v-model="store.bodyMode"
        label="Show mails as"
        :options="[
          { value: 'html', label: 'HTML' },
          { value: 'text', label: 'Text' },
        ]"
      />
      <p class="hint">A mail with only one of the two is always shown as that one.</p>
    </section>
    <section>
      <h3>Remote images</h3>
      <SegmentedToggle
        v-model="store.remoteImages"
        label="Remote images"
        :options="[
          { value: 'block', label: 'Block' },
          { value: 'allow', label: 'Always load' },
        ]"
      />
      <p class="hint">
        A remote image tells the sender that and when you read the mail. Blocked images are listed
        above the mail, with a button to load them for that one mail.
      </p>
    </section>
    <section>
      <h3>Styles of mails</h3>
      <SegmentedToggle
        v-model="store.mailStyles"
        label="Styles of mails"
        :options="[
          { value: 'block', label: 'Block' },
          { value: 'allow', label: 'Always show' },
        ]"
      />
      <p class="hint">
        Allowed styles are filtered: no imports, no scripted values, nothing fixed over the page.
      </p>
    </section>
    <OnlineOnly>
      <section>
        <h3>Mark mails read</h3>
        <SegmentedToggle
          v-model="store.autoRead"
          label="Mark mails read"
          :options="[
            { value: 'off', label: 'Off' },
            { value: 'open', label: 'When opened' },
            { value: 'scrolled', label: 'When scrolled to the end' },
          ]"
        />
        <p class="hint">
          Marks an unread mail read by itself, in the full screen mail view only (not in the example
          mail panel of the rule editor). A mail you mark unread by hand stays unread until you open
          it again. This needs ACTIONS_ENABLED=true on the server and is kept there, so every
          browser has the same.
        </p>
      </section>
    </OnlineOnly>
    <h2>Offline cache</h2>
    <OnlineOnly>
      <section>
        <h3>Mails kept for offline use</h3>
        <label class="check">
          <input v-model="store.cacheUnread" type="checkbox" />
          Unread mails of the folders I opened (not the INBOX)
        </label>
        <label class="check">
          <input v-model="store.cacheOpenedUnread" type="checkbox" />
          Mails I opened while they were unread
        </label>
        <label class="check">
          <input v-model="store.cacheInbox" type="checkbox" />
          The newest
          <input
            v-model.number="store.cacheInboxCount"
            type="number"
            min="0"
            step="10"
            aria-label="Number of newest INBOX mails to keep"
            :disabled="!store.cacheInbox"
          />
          INBOX mails of each account
        </label>
        <label class="check">
          Drop mails not viewed for
          <input
            v-model.number="store.cacheMaxAgeDays"
            type="number"
            min="0"
            aria-label="Days after which an unviewed mail leaves the cache"
          />
          days (0 keeps them)
        </label>
        <p class="hint">
          The INBOX follows the newest-mails setting. A mail leaves the cache once it is read,
          unless it is one of the newest INBOX mails, and after the days above without a visit.
          Attachments are never cached. These settings are kept on the server, so every browser has
          the same.
        </p>
      </section>
    </OnlineOnly>
    <section>
      <h3>Mail list page size</h3>
      <label class="check">
        Mails per page
        <select v-model.number="store.pageSize" aria-label="Mails per page of the mail list">
          <option v-for="size in PAGE_SIZES" :key="size" :value="size">{{ size }}</option>
        </select>
      </label>
      <p class="hint">
        Smaller pages load faster on a slow server. After a 502 answer a folder asks for smaller
        pages by itself, down to 5. A folder can also get its own size in the header of its mail
        list.
      </p>
      <label v-if="reduced.length" class="check">
        <select v-model="resetTarget" aria-label="Folders to reset the page size of">
          <option value="">All folders</option>
          <option v-for="item in reduced" :key="item.key" :value="item.key">
            {{ accountName(item.accountId) }} / {{ item.folder }} ({{ item.size }})
          </option>
        </select>
        <button type="button" @click="resetSizes">Reset page size</button>
      </label>
    </section>
    <h2>Rule editor</h2>
    <section>
      <h3>Copy cut blocks to the clipboard</h3>
      <SegmentedToggle
        v-model="store.copyCut"
        label="Copy cut blocks to the clipboard"
        :options="[
          { value: 'on', label: 'On' },
          { value: 'off', label: 'Off' },
        ]"
      />
      <p class="hint">
        A cut block is always kept in the editor. With this on its YAML also goes to the clipboard,
        which clipboard history managers may record.
      </p>
    </section>
    <section>
      <h3>Paste from the clipboard</h3>
      <SegmentedToggle
        v-model="store.readPaste"
        label="Paste from the clipboard"
        :options="[
          { value: 'on', label: 'On' },
          { value: 'off', label: 'Off' },
        ]"
      />
      <p class="hint">
        Paste tries the clipboard first and takes the last cut block when it holds no rule block.
        Browsers may ask for permission to read the clipboard.
      </p>
    </section>
    <h2>MCP server</h2>
    <OnlineOnly>
      <McpTokens />
    </OnlineOnly>
  </main>
</template>
