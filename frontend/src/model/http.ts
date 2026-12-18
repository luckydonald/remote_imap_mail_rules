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

/** Turns an unsuccessful response into an `ApiError`, reading FastAPI's `detail` (a string, a list of strings or validation errors). */
export async function failure(response: Response): Promise<ApiError> {
  let messages = [`The server answered ${response.status}.`]
  let detail: unknown
  try {
    const body = (await response.json()) as { detail?: unknown }
    detail = body.detail
    if (typeof body.detail === 'string') messages = [body.detail]
    else if (typeof body.detail === 'object' && body.detail !== null && !Array.isArray(body.detail))
      messages = [`The server answered ${response.status}.`]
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
