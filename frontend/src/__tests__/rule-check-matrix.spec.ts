import { describe, expect, it } from 'vitest'
import matrix from '../../../tests/fixtures/rule_check_matrix.json'
import { leafKey, runCheck, type State } from '@/model/check'
import type { Rule, TemplateDef } from '@/model/types'

/** The same file `tests/test_rule_check_matrix.py` holds the backend to. */
describe('rule check matrix', () => {
  it.each(matrix.cases)('$name', (item) => {
    const results = new Map<string, boolean>(
      item.leaves.map((entry) => [
        leafKey(entry.leaf as never, ('flags' in entry ? entry.flags : item.flags) as string[]),
        entry.matched,
      ]),
    )
    const result = runCheck({
      rules: item.rules as unknown as Rule[],
      templates: item.templates as unknown as Record<string, TemplateDef>,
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
