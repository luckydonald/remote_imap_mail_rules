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
import { ApiError } from '../http'
import { listAccounts, type Account } from '../accounts-api'
import { isNetworkError, setOnline } from '../online'
import {
  loadAccounts,
  loadDetail,
  loadFolders,
  loadPage,
  loadPageSize,
  MIN_PAGE_SIZE,
  PAGE_SIZE,
  savePageSize,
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

/** Asks for a page; on a 502 the page size is halved (down to `MIN_PAGE_SIZE`) and remembered for the folder. */
async function listPageShrinking(
  accountId: string,
  folder: string,
  before: number | null,
  limit: number,
): Promise<Page> {
  let size = await loadPageSize(accountId, folder, limit)
  for (;;) {
    try {
      return await listMessages(accountId, folder, before, size)
    } catch (caught) {
      if (!(caught instanceof ApiError) || caught.status !== 502 || size <= MIN_PAGE_SIZE)
        throw caught
      size = Math.max(MIN_PAGE_SIZE, Math.floor(size / 2))
      await savePageSize(accountId, folder, size)
    }
  }
}

export async function readPage(
  accountId: string,
  folder: string,
  before: number | null,
  limit = PAGE_SIZE,
): Promise<Page> {
  try {
    const page = await listPageShrinking(accountId, folder, before, limit)
    setOnline(true)
    await savePage(accountId, folder, before, page)
    return page
  } catch (caught) {
    if (!isNetworkError(caught)) throw caught
    setOnline(false)
    const cached = await loadPage(accountId, folder, before, limit)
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
