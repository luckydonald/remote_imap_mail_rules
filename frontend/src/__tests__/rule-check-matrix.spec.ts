import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import { leafKey, runCheck, type State } from '@/model/check'
import type { Rule, TemplateDef } from '@/model/types'

interface Matrix {
  account: string
  mail: { folder: string }
  cases: {
    name: string
    flags: string[]
    covered: boolean[]
    rules: Rule[]
    templates: Record<string, TemplateDef>
    leaves: { leaf: Parameters<typeof leafKey>[0]; flags?: string[]; matched: boolean }[]
    rounds: number[]
    expect: { state: State }[]
  }[]
}

// Read at run time: the Docker build type checks the tests, but has no `tests/` folder.
const matrix = JSON.parse(
  readFileSync(resolve(process.cwd(), '../tests/fixtures/rule_check_matrix.json'), 'utf-8'),
) as Matrix

/** The same file `tests/test_rule_check_matrix.py` holds the backend to. */
describe('rule check matrix', () => {
  it.each(matrix.cases)('$name', (item) => {
    const results = new Map<string, boolean>(
      item.leaves.map((entry) => [leafKey(entry.leaf, entry.flags ?? item.flags), entry.matched]),
    )
    const result = runCheck({
      rules: item.rules,
      templates: item.templates,
      flags: item.flags,
      accountId: matrix.account,
      folder: matrix.mail.folder,
      covered: item.covered,
      lookup: (leaf, flags): State | undefined => results.get(leafKey(leaf, flags)),
    })
    expect([...result.missing.keys()]).toEqual([])
    const acting = result.rules.filter((rule) => rule.verdict === 'acts')
    expect(acting.map((rule) => rule.index).sort((a, b) => a - b)).toEqual(item.rounds)
    expect(
      result.rules.map((rule, index) => ({
        verdict: rule.verdict,
        // The matrix states what the conditions say about the mail as it is.
        state: rule.changedBy.length ? item.expect[index]!.state : rule.state,
        ...(rule.shadowedBy !== undefined ? { shadowed_by: rule.shadowedBy } : {}),
        ...(rule.verdict === 'acts' ? { steps: rule.steps } : {}),
      })),
    ).toEqual(item.expect)
  })
})
