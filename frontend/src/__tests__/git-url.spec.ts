import { describe, expect, it } from 'vitest'
import { remoteWithUser, urlForAuth, urlMatchesAuth } from '@/model/git-url'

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

describe('urlForAuth', () => {
  it('converts https to ssh, dropping the username', () => {
    expect(urlForAuth('https://me@github.com/me/rules.git', 'ssh')).toBe(
      'git@github.com:me/rules.git',
    )
    expect(urlForAuth('https://github.com/me/rules.git', 'ssh')).toBe('git@github.com:me/rules.git')
  })

  it('converts ssh to https', () => {
    expect(urlForAuth('git@github.com:me/rules.git', 'https')).toBe(
      'https://github.com/me/rules.git',
    )
    expect(urlForAuth('ssh://git@github.com:22/me/rules.git', 'https')).toBe(
      'https://github.com/me/rules.git',
    )
  })

  it('leaves matching, unknown and uncredentialed URLs alone', () => {
    expect(urlForAuth('git@github.com:me/rules.git', 'ssh')).toBe('git@github.com:me/rules.git')
    expect(urlForAuth('https://github.com/me/rules.git', 'https')).toBe(
      'https://github.com/me/rules.git',
    )
    expect(urlForAuth('/srv/rules.git', 'ssh')).toBe('/srv/rules.git')
    expect(urlForAuth('https://github.com/me/rules.git', 'none')).toBe(
      'https://github.com/me/rules.git',
    )
    expect(urlForAuth('', 'ssh')).toBe('')
  })
})

describe('urlMatchesAuth', () => {
  it('checks the scheme against the credentials', () => {
    expect(urlMatchesAuth('https://github.com/me/rules.git', 'https')).toBe(true)
    expect(urlMatchesAuth('https://github.com/me/rules.git', 'ssh')).toBe(false)
    expect(urlMatchesAuth('git@github.com:me/rules.git', 'ssh')).toBe(true)
    expect(urlMatchesAuth('ssh://git@github.com/me/rules.git', 'ssh')).toBe(true)
    expect(urlMatchesAuth('git@github.com:me/rules.git', 'https')).toBe(false)
  })

  it('accepts an empty URL and no credentials', () => {
    expect(urlMatchesAuth('', 'ssh')).toBe(true)
    expect(urlMatchesAuth('/srv/rules.git', 'none')).toBe(true)
  })
})
