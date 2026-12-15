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
