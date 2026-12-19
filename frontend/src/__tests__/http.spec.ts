import { describe, expect, it } from 'vitest'
import { failure } from '@/model/http'

describe('failure', () => {
  it('shows what the mail server said', async () => {
    const detail = { code: 'imap_limit', message: 'Too many connections.', server: '[LIMIT] full' }
    const error = await failure(new Response(JSON.stringify({ detail }), { status: 429 }))
    expect(error.message).toBe('Too many connections. The mail server said: [LIMIT] full')
  })

  it('tells a gateway answer without JSON apart from a mail server error', async () => {
    const error = await failure(new Response('<html>Bad Gateway</html>', { status: 502 }))
    expect(error.message).toContain('a proxy in front of it')
  })
})
