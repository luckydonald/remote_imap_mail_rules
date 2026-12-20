import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SettingsWatching from '@/components/SettingsWatching.vue'
import type { Watch } from '@/model/watch-api'

const answer: Watch = {
  mode: 'auto',
  watcher_enabled: true,
  accounts: [
    {
      account_id: 'a',
      name: 'Home',
      live_count: 1,
      folders: [
        { folder: 'INBOX', name: 'INBOX', mode: 'auto', live: true, reason: 'inbox' },
        { folder: 'Lists', name: 'Lists', mode: 'auto', live: false, reason: 'many_folders' },
      ],
    },
  ],
}

describe('SettingsWatching', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows what each folder gets and sends a changed setting', async () => {
    const fetch = vi.fn<typeof globalThis.fetch>(async () => Response.json(answer))
    vi.stubGlobal('fetch', fetch)
    const wrapper = mount(SettingsWatching)
    await flushPromises()
    expect(wrapper.text()).toContain('1 of 2 folders live')
    expect(wrapper.text()).toContain('Scheduled: more than 10 folders')

    const toggle = wrapper.get('[aria-label="Watching of Lists"]')
    await toggle.findAll('button')[1]!.trigger('click')
    await flushPromises()
    const [url, init] = fetch.mock.calls[1]!
    expect(url).toBe('/api/watch')
    expect(JSON.parse(String(init?.body))).toEqual({
      folders: [{ account_id: 'a', folder: 'Lists', mode: 'live' }],
    })
  })
})
