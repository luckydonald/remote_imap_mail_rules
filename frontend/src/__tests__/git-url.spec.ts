import { describe, expect, it } from 'vitest'
import { remoteWithUser } from '@/model/git-url'

describe('remoteWithUser', () => {
  it('adds the username to an https URL', () => {
    expect(remoteWithUser('https://github.com/me/rules.git', 'me')).toBe(
      'https://me@github.com/me/rules.git',
    )
  })

  it('replaces a username already in the URL', () => {
    expect(remoteWithUser('https://old@github.com/me/rules.git', 'new')).toBe(
      'https://new@github.com/me/rules.git',
    )
    expect(remoteWithUser('https://old:pw@github.com/me/rules.git', 'new')).toBe(
      'https://new@github.com/me/rules.git',
    )
  })

  it('removes the username when it is empty', () => {
    expect(remoteWithUser('https://old@github.com/me/rules.git', ' ')).toBe(
      'https://github.com/me/rules.git',
    )
  })

  it('encodes special characters', () => {
    expect(remoteWithUser('https://github.com/x.git', 'a@b')).toBe('https://a%40b@github.com/x.git')
  })

  it('leaves other URLs alone', () => {
    for (const url of [
      'git@github.com:me/rules.git',
      'ssh://git@github.com/me/rules.git',
      '/srv/rules.git',
      '',
    ]) {
      expect(remoteWithUser(url, 'me')).toBe(url)
    }
  })
})
