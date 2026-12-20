/** Client of how the server watches each folder, `GET` and `PUT /api/watch`. */

import { failure } from './http'

const BASE = '/api/watch'

/** `live` has its own connection and reacts at once, `scheduled` is checked in turn, `auto` leaves it to the next setting up. */
export type WatchMode = 'auto' | 'live' | 'scheduled'

export type WatchReason =
  | 'folder_setting'
  | 'main_setting'
  | 'few_folders'
  | 'many_folders'
  | 'inbox'
  | 'over_limit'
  | 'no_idle'

export interface WatchedFolder {
  /** The server's name, what a change is sent with. */
  folder: string
  name: string
  mode: WatchMode
  live: boolean
  reason: WatchReason
}

export interface WatchedAccount {
  account_id: string
  name: string
  folders: WatchedFolder[]
  live_count: number
}

export interface Watch {
  mode: WatchMode
  watcher_enabled: boolean
  accounts: WatchedAccount[]
}

export interface WatchUpdate {
  mode?: WatchMode
  folders?: { account_id: string; folder: string; mode: WatchMode }[]
}

export async function fetchWatch(): Promise<Watch> {
  const response = await fetch(BASE)
  if (!response.ok) throw await failure(response)
  return (await response.json()) as Watch
}

export async function saveWatch(update: WatchUpdate): Promise<Watch> {
  const response = await fetch(BASE, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(update),
  })
  if (!response.ok) throw await failure(response)
  return (await response.json()) as Watch
}
