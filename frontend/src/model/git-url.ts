import type { AuthMethod } from '@/model/git-api'

/**
 * Puts `username@` into an `https://` remote URL, replacing any user info already there.
 * An empty username removes it, other schemes (`git@host:path`, `ssh://`, local paths) are returned unchanged.
 */
export function remoteWithUser(url: string, username: string): string {
  const match = /^(https:\/\/)(?:[^/@]*@)?(.*)$/i.exec(url.trim())
  if (!match) return url
  const user = username.trim()
  return `${match[1]}${user ? `${encodeURIComponent(user)}@` : ''}${match[2]}`
}

const HTTP_URL = /^https?:\/\//i
const SCP_URL = /^(?:[\w.-]+@)?([\w.-]+):(?!\/\/)(.+)$/
const SSH_PREFIX = /^ssh:\/\//i

function isSshUrl(url: string): boolean {
  return SSH_PREFIX.test(url) || /^[\w.-]+@[\w.-]+:/.test(url)
}

/** Whether the remote URL can work with the credentials; an empty URL, or no credentials, always can. */
export function urlMatchesAuth(url: string, method: AuthMethod): boolean {
  const trimmed = url.trim()
  if (!trimmed) return true
  if (method === 'https') return HTTP_URL.test(trimmed)
  if (method === 'ssh') return isSshUrl(trimmed)
  return true
}

/**
 * Rewrites a remote URL for the credentials: `git@host:owner/repo.git` or `ssh://…` for the SSH deploy key,
 * `https://host/owner/repo.git` for the HTTPS token (no username, `remoteWithUser` adds that).
 * A URL that cannot be converted, and the credentials `none`, leave it unchanged.
 */
export function urlForAuth(url: string, method: AuthMethod): string {
  const trimmed = url.trim()
  if (method === 'ssh') {
    const match = /^https?:\/\/(?:[^/@]*@)?([^/:]+)(?::\d+)?\/(.+)$/i.exec(trimmed)
    return match ? `git@${match[1]}:${match[2]}` : url
  }
  if (method === 'https') {
    const ssh = /^ssh:\/\/(?:[^/@]*@)?([^/:]+)(?::\d+)?\/(.+)$/i.exec(trimmed)
    if (ssh) return `https://${ssh[1]}/${ssh[2]}`
    const scp = SCP_URL.exec(trimmed)
    if (scp && !HTTP_URL.test(trimmed)) return `https://${scp[1]}/${scp[2]}`
  }
  return url
}
