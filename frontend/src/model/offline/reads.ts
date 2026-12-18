/**
 * The read calls of the mail browser with the offline cache behind them: the network first (and written through),
 * the cache when the network fails. An answer of the server, even an error, is never replaced by the cache.
 */

import {
  getMessage,
  listFolders,
  listMessages,
  type BodyOptions,
  type Detail,
  type Folder,
  type Page,
} from '../mail-api'
import { listAccounts, type Account } from '../accounts-api'
import { isNetworkError, setOnline } from '../online'
import {
  loadAccounts,
  loadDetail,
  loadFolders,
  loadPage,
  loadedFor,
  rememberLoaded,
  saveAccounts,
  saveDetail,
  saveFolders,
  savePage,
  touchDetail,
  type CacheRules,
} from './cache'

export async function readAccounts(): Promise<Account[]> {
  try {
    const found = await listAccounts()
    setOnline(true)
    await saveAccounts(found)
    return found
  } catch (caught) {
    if (!isNetworkError(caught)) throw caught
    setOnline(false)
    const cached = await loadAccounts()
    if (cached) return cached
    throw caught
  }
}

export async function readFolders(accountId: string): Promise<Folder[]> {
  try {
    const found = await listFolders(accountId)
    setOnline(true)
    await saveFolders(accountId, found)
    return found
  } catch (caught) {
    if (!isNetworkError(caught)) throw caught
    setOnline(false)
    const cached = await loadFolders(accountId)
    if (cached) return cached
    throw caught
  }
}

export async function readPage(
  accountId: string,
  folder: string,
  before: number | null,
): Promise<Page> {
  try {
    const page = await listMessages(accountId, folder, before)
    setOnline(true)
    await savePage(accountId, folder, before, page)
    return page
  } catch (caught) {
    if (!isNetworkError(caught)) throw caught
    setOnline(false)
    const cached = await loadPage(accountId, folder, before)
    if (cached) return cached
    throw caught
  }
}

/** `opened` is true for a mail the user opened, false for a background prefetch. */
export async function readMail(
  accountId: string,
  folder: string,
  uid: number,
  options: BodyOptions,
  rules: CacheRules,
  opened = true,
): Promise<Detail> {
  try {
    // What the user allowed for this mail before is always asked for again, so the cache keeps the allowed variant.
    const loaded = await loadedFor(accountId, folder, uid)
    const wanted: BodyOptions = {
      remoteImages: Boolean(options.remoteImages) || Boolean(loaded.remoteImages),
      styles: Boolean(options.styles) || Boolean(loaded.styles),
    }
    const found = await getMessage(accountId, folder, uid, wanted)
    setOnline(true)
    await rememberLoaded(accountId, folder, uid, wanted)
    await saveDetail(accountId, folder, found, rules, opened)
    return found
  } catch (caught) {
    if (!isNetworkError(caught)) throw caught
    setOnline(false)
    const cached = await loadDetail(accountId, folder, uid)
    if (cached) {
      await touchDetail(accountId, folder, uid)
      return cached
    }
    throw caught
  }
}
