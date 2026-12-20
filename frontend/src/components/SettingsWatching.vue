<script setup lang="ts">
/** Which folders of the rules the server watches live and which in turn: the main setting and one per folder. */
import { onMounted, ref } from 'vue'
import { describeError } from '@/model/http'
import {
  fetchWatch,
  saveWatch,
  type Watch,
  type WatchedFolder,
  type WatchMode,
  type WatchReason,
  type WatchUpdate,
} from '@/model/watch-api'
import { useOnline } from '@/model/online'
import SegmentedToggle from './SegmentedToggle.vue'

const MODES: { value: WatchMode; label: string }[] = [
  { value: 'auto', label: 'Auto' },
  { value: 'live', label: 'Live' },
  { value: 'scheduled', label: 'Scheduled' },
]

const REASONS: Record<WatchReason, string> = {
  folder_setting: 'set for this folder',
  main_setting: 'main setting',
  few_folders: 'at most 10 folders',
  many_folders: 'more than 10 folders',
  inbox: 'INBOX',
  over_limit: 'no connection left',
  no_idle: 'the mail server cannot push',
}

const { isOnline } = useOnline()
const watch = ref<Watch | null>(null)
const error = ref('')
const busy = ref(false)

async function run(request: () => Promise<Watch>): Promise<void> {
  busy.value = true
  error.value = ''
  try {
    watch.value = await request()
  } catch (reason) {
    error.value = describeError(reason)
  } finally {
    busy.value = false
  }
}

const reload = () => run(fetchWatch)
const save = (update: WatchUpdate) => run(() => saveWatch(update))

function setFolder(accountId: string, folder: WatchedFolder, mode: WatchMode): Promise<void> {
  return save({ folders: [{ account_id: accountId, folder: folder.folder, mode }] })
}

onMounted(() => {
  if (isOnline.value) void reload()
})
</script>

<template>
  <main class="settings-view settings-watching">
    <h2>
      Watching
      <button
        type="button"
        class="ghost"
        :disabled="busy"
        aria-label="Reload folders"
        @click="reload"
      >
        ↻
      </button>
    </h2>
    <p class="hint">
      A live folder keeps its own connection to the mail server and reacts at once. Scheduled
      folders share one connection and are checked in turn, once per poll interval.
    </p>
    <p v-if="error" class="error">{{ error }}</p>
    <template v-if="watch">
      <p v-if="!watch.watcher_enabled" class="hint">The watcher is off on this server.</p>
      <section>
        <h3>All folders</h3>
        <SegmentedToggle
          :model-value="watch.mode"
          label="All folders"
          :options="MODES"
          @update:model-value="save({ mode: $event })"
        />
        <p class="hint">
          Auto keeps up to 10 folders of an account live, with more only the INBOX. Scheduled keeps
          only the INBOX live.
        </p>
      </section>
      <section v-for="account in watch.accounts" :key="account.account_id">
        <h3>{{ account.name }}</h3>
        <p v-if="account.folders.length === 0" class="hint">
          No folders yet. Either no rule names one of this account, or the server has not listed
          them yet, then reload.
        </p>
        <template v-else>
          <p class="hint">{{ account.live_count }} of {{ account.folders.length }} folders live</p>
          <ul :aria-label="`Folders of ${account.name}`">
            <li v-for="folder in account.folders" :key="folder.folder">
              <span class="folder">
                {{ folder.name }}
                <small
                  >{{ folder.live ? 'Live' : 'Scheduled' }}: {{ REASONS[folder.reason] }}</small
                >
              </span>
              <SegmentedToggle
                :model-value="folder.mode"
                :label="`Watching of ${folder.name}`"
                :options="MODES"
                @update:model-value="setFolder(account.account_id, folder, $event)"
              />
            </li>
          </ul>
        </template>
      </section>
    </template>
    <p v-else-if="!error" class="hint">Loading…</p>
  </main>
</template>

<style scoped lang="scss">
ul {
  list-style: none;
  padding: 0;
}

li {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 0.5rem;
  padding: 0.4rem 0;
  border-bottom: 1px solid var(--border);
}

.folder {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
