/** Client of the rule check: the server evaluates single conditions against one mail. */

import { failure } from './http'

export interface LeafValue {
  text: string
  /** Whether this value satisfies the condition, `null` for `presence`. */
  hit: boolean | null
}

export interface LeafResult {
  /** `null` with `error` set. */
  matched: boolean | null
  missing: boolean
  values: LeafValue[]
  more: number
  expected: string[]
  error: string | null
}

export interface CheckLocation {
  folder: string
  recursive: boolean
}

export interface CheckRequest {
  account_id: string
  folder: string
  uid: number
  leaves: Record<string, unknown>
  flags: string[]
  locations: CheckLocation[]
  refresh: boolean
}

export interface CheckResponse {
  flags: string[]
  leaves: Record<string, LeafResult>
  locations: boolean[]
}

export async function checkLeaves(request: CheckRequest): Promise<CheckResponse> {
  const response = await fetch('/api/dry-run/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
  if (!response.ok) throw await failure(response)
  return (await response.json()) as CheckResponse
}
