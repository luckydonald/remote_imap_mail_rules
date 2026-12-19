/** The wording of the rule check. */

import type { RuleCheck, State, Verdict } from './check'
import { describeStep } from './dry-run'

const LABELS: Record<Verdict, string> = {
  acts: 'matches',
  shadowed: 'shadowed',
  no_match: 'does not match',
  disabled: 'disabled',
  not_covered: 'other folder',
}

export function mark(state: State): string {
  return state === null ? '…' : state ? '✓' : '✗'
}

export function markClass(state: State): string {
  return state === null ? 'unknown' : state ? 'yes' : 'no'
}

export function verdictLabel(verdict: Verdict | null): string {
  return verdict === null ? 'checking…' : LABELS[verdict]
}

/** One sentence on what the rule would do with the mail. */
export function verdictText(check: RuleCheck): string {
  const conditions = check.state === false ? 'do not match' : 'match'
  switch (check.verdict) {
    case 'acts':
      return check.steps.length
        ? `Matches, it would ${check.steps.map(describeStep).join(', ')}.`
        : 'Matches, but the rule has no actions.'
    case 'shadowed':
      return `Matches, but the earlier rule "${check.shadowedBy}" wins.`
    case 'no_match':
      return 'Does not match.'
    case 'disabled':
      return check.state === null
        ? 'The rule is disabled.'
        : `The rule is disabled. Its conditions ${conditions}.`
    case 'not_covered':
      return check.state === null
        ? 'The rule does not look at this folder.'
        : `The rule does not look at this folder. Its conditions ${conditions}.`
    default:
      return 'Checking…'
  }
}
