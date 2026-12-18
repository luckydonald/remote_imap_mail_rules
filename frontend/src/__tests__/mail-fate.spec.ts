import { describe, expect, it } from 'vitest'
import { ApiError } from '@/model/http'
import { fateOf } from '@/model/mail-api'
import { describeUserAction } from '@/model/mail-format'

describe('fateOf', () => {
  it('reads a moved answer', () => {
    const error = new ApiError(['x'], 404, {
      status: 'moved',
      account_id: 'a',
      folder: 'Sent',
      uid: 7,
    })
    expect(fateOf(error)).toEqual({ status: 'moved', accountId: 'a', folder: 'Sent', uid: 7 })
  })

  it('reads a gone answer', () => {
    const error = new ApiError(['x'], 404, {
      status: 'gone',
      account_id: null,
      folder: null,
      uid: null,
    })
    expect(fateOf(error)?.status).toBe('gone')
  })

  it('ignores a plain 404, other statuses and other errors', () => {
    expect(fateOf(new ApiError(['No such message.'], 404, 'No such message.'))).toBeNull()
    expect(fateOf(new ApiError(['x'], 502, { status: 'gone' }))).toBeNull()
    expect(fateOf(new Error('x'))).toBeNull()
  })
})

describe('describeUserAction', () => {
  it('names the folder of a move by another client', () => {
    expect(describeUserAction({ type: 'gone', moved_to: { folder: 'Sent' } })).toContain(
      'Moved to Sent',
    )
  })
})
