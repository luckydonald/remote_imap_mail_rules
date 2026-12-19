/** Shared by the clients of the authenticated server endpoints. */

export class ApiError extends Error {
  readonly messages: string[]
  readonly status: number
  /** FastAPI's `detail` as sent, for answers that carry an object (e.g. a mail that moved). */
  readonly detail: unknown

  constructor(messages: string[], status = 0, detail: unknown = undefined) {
    super(messages.join('; '))
    this.messages = messages
    this.status = status
    this.detail = detail
  }
}

/** The text of a mail server failure, `detail` `{code, message, server}`; `null` for other objects. */
function mailServerText(detail: object): string | null {
  const { message, server } = detail as { message?: unknown; server?: unknown }
  if (typeof message !== 'string') return null
  return typeof server === 'string' ? `${message} The mail server said: ${server}` : message
}

/** Turns an unsuccessful response into an `ApiError`, reading FastAPI's `detail` (a string, a list of strings or validation errors). */
export async function failure(response: Response): Promise<ApiError> {
  // A gateway status without JSON did not come from our server's code, so it must not read like a mail server error.
  let messages = [
    [502, 503, 504].includes(response.status)
      ? `The server answered ${response.status} without details: the app server, or a proxy in front of it, did not respond.`
      : `The server answered ${response.status}.`,
  ]
  let detail: unknown
  try {
    const body = (await response.json()) as { detail?: unknown }
    detail = body.detail
    if (typeof body.detail === 'string') messages = [body.detail]
    else if (typeof body.detail === 'object' && body.detail !== null && !Array.isArray(body.detail))
      messages = [mailServerText(body.detail) ?? `The server answered ${response.status}.`]
    else if (Array.isArray(body.detail))
      messages = body.detail.map((item) =>
        typeof item === 'object' && item !== null && 'msg' in item
          ? `${((item as { loc?: unknown[] }).loc ?? []).slice(1).join('.')}: ${String((item as { msg: unknown }).msg)}`
          : String(item),
      )
  } catch {
    // keep the status message
  }
  return new ApiError(messages, response.status, detail)
}

export function describeError(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}
