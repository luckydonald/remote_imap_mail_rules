/**
 * The rule check without the leaves: templates filled in, `all` / `any` / `not` combined and the rule order followed.
 * The server only evaluates single conditions (`/api/dry-run/check`), which this asks for through a `Lookup`.
 *
 * `runCheck` copies `plan_steps` / `run_chain` of `actions.py`. Both sides must pass `tests/fixtures/rule_check_matrix.json`,
 * so a change to either one needs a case there.
 */

import type { Step } from './dry-run'
import { isVar, type Action, type Expression, type Rule, type TemplateDef } from './types'

const MAX_ROUNDS = 10
const SEEN = '\\Seen'
const FLAGGED = '\\Flagged'
const FLAG_FIELDS = ['seen', 'flagged', 'answered', 'draft', 'deleted', 'keywords']

/** `true` / `false`, or `null` while a condition is not known yet. */
export type State = boolean | null

export interface TemplateLabel {
  ref: string
  variables: Record<string, unknown>
}

interface NodeBase {
  /** The expression of the editor this stands for; unset inside a template, which the editor shows as one block. */
  source?: Expression
  /** The template uses that led here, outermost first. */
  templates: TemplateLabel[]
}

export type CheckNode = NodeBase &
  (
    | { kind: 'all' | 'any'; children: CheckNode[] }
    | { kind: 'not'; child: CheckNode }
    | { kind: 'leaf'; leaf: Expression }
    /** A template that does not exist or leads back to itself, or a variable without a value. */
    | { kind: 'unknown' }
  )

type Scope = Record<string, unknown>

class Unbound extends Error {}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function substitute(value: unknown, scope: Scope): unknown {
  if (isVar(value)) {
    const found = scope[value.var]
    if (found === undefined) throw new Unbound(value.var)
    return found
  }
  if (Array.isArray(value)) return value.map((item) => substitute(item, scope))
  if (!isObject(value)) return value
  return Object.fromEntries(
    Object.entries(value).map(([key, item]) => [key, substitute(item, scope)]),
  )
}

/** Like `bind` of the backend: the variables of a use may refer to those of the template around it. */
function bind(value: unknown, scope: Scope): unknown {
  if (isVar(value)) return scope[value.var]
  if (Array.isArray(value)) return value.map((item) => bind(item, scope))
  if (!isObject(value)) return value
  return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, bind(item, scope)]))
}

/** The expression with its templates filled in, as a tree of groups and concrete conditions. */
export function resolveExpression(
  expr: Expression,
  definitions: Record<string, TemplateDef>,
  scope: Scope = {},
  labels: TemplateLabel[] = [],
): CheckNode {
  const base = { templates: [], ...(labels.length === 0 ? { source: expr } : {}) }
  const inside = (child: Expression) => resolveExpression(child, definitions, scope, labels)
  if (expr.type === 'all' || expr.type === 'any')
    return { ...base, kind: expr.type, children: expr.conditions.map(inside) }
  if (expr.type === 'not') return { ...base, kind: 'not', child: inside(expr.condition) }
  if (expr.type === 'template') {
    const def = definitions[expr.ref]
    if (!def || labels.some((label) => label.ref === expr.ref)) return { ...base, kind: 'unknown' }
    const variables = bind(expr.variables, scope) as Scope
    const label = { ref: expr.ref, variables: { ...variables } }
    const content = resolveExpression(def.content, definitions, { ...def.defaults, ...variables }, [
      ...labels,
      label,
    ])
    return {
      ...content,
      templates: [label, ...content.templates],
      ...(labels.length === 0 ? { source: expr } : {}),
    }
  }
  try {
    return { ...base, kind: 'leaf', leaf: substitute(expr, scope) as Expression }
  } catch (error) {
    if (error instanceof Unbound) return { ...base, kind: 'unknown' }
    throw error
  }
}

/** JSON with sorted keys, so equal content gives equal text. */
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`
  if (!isObject(value)) return JSON.stringify(value) ?? 'null'
  const entries = Object.keys(value)
    .filter((key) => value[key] !== undefined)
    .sort()
    .map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`)
  return `{${entries.join(',')}}`
}

export function dependsOnFlags(leaf: Expression): boolean {
  return 'field' in leaf && typeof leaf.field === 'string' && FLAG_FIELDS.includes(leaf.field)
}

/** What a result of a condition is stored under: its content, plus the flags where those matter. */
export function leafKey(leaf: Expression, flags: string[]): string {
  const key = canonical(leaf)
  return dependsOnFlags(leaf) ? `${key}@${canonical([...flags].sort())}` : key
}

/** The result of a condition under these flags: `undefined` not asked yet, `null` the server could not tell. */
export type Lookup = (leaf: Expression, flags: string[]) => State | undefined

/**
 * The state of a tree. Every child is looked at, so all missing conditions are asked for at once.
 * One false child decides an `all` and one true child an `any`, even while others are unknown.
 */
export function stateOf(
  node: CheckNode,
  flags: string[],
  lookup: Lookup,
  states?: Map<CheckNode, State>,
): State {
  let state: State = null
  if (node.kind === 'leaf') state = lookup(node.leaf, flags) ?? null
  else if (node.kind === 'not') {
    const child = stateOf(node.child, flags, lookup, states)
    state = child === null ? null : !child
  } else if (node.kind === 'all' || node.kind === 'any') {
    const children = node.children.map((child) => stateOf(child, flags, lookup, states))
    const decides = node.kind === 'any'
    if (children.includes(decides)) state = decides
    else state = children.includes(null) ? null : !decides
  }
  states?.set(node, state)
  return state
}

function has(flags: string[], flag: string): boolean {
  return flags.some((item) => item.toLowerCase() === flag.toLowerCase())
}

function flagChange(action: Exclude<Action, { type: 'move' }>): [string, boolean] {
  if (action.type === 'mark_read') return [SEEN, true]
  if (action.type === 'mark_unread') return [SEEN, false]
  if (action.type === 'flag') return [FLAGGED, action.value !== false]
  return [String(action.keyword), action.value !== false]
}

export interface Place {
  accountId: string
  folder: string
}

/** The steps of a rule's actions for the mail (`plan_steps`), and the flags it has afterwards. */
export function planSteps(
  actions: Action[],
  flags: string[],
  place: Place,
): { steps: Step[]; flags: string[] } {
  let current = flags
  const steps: Step[] = []
  let move: Step | null = null
  const step = (
    type: string,
    args: Record<string, unknown>,
    status: Step['status'] = 'planned',
    reason: string | null = null,
  ): Step => ({ type, args, status, reason })
  for (const action of actions) {
    if (action.type === 'move') {
      const other =
        action.account_id !== undefined &&
        String(action.account_id).toLowerCase() !== place.accountId.toLowerCase()
      const args = {
        folder: action.folder,
        ...(other ? { account_id: action.account_id } : {}),
      }
      if (move) steps.push(step('move', args, 'skipped', 'superseded'))
      else if (action.folder === place.folder && !other)
        steps.push(step('move', args, 'noop', 'already'))
      else move = step('move', args)
      continue
    }
    const [name, wanted] = flagChange(action)
    const args = {
      ...(action.type === 'keyword' ? { keyword: name } : {}),
      ...(action.type === 'keyword' || action.type === 'flag' ? { value: wanted } : {}),
    }
    if (has(current, name) === wanted) {
      steps.push(step(action.type, args, 'noop', 'already'))
      continue
    }
    steps.push(step(action.type, args))
    current = current.filter((item) => item.toLowerCase() !== name.toLowerCase())
    if (wanted) current = [...current, name]
  }
  return { steps: move ? [...steps, move] : steps, flags: current }
}

export type Verdict = 'acts' | 'shadowed' | 'no_match' | 'disabled' | 'not_covered'

export interface RuleCheck {
  index: number
  name: string
  /** `null` while it is not decided. */
  verdict: Verdict | null
  /** The rule that wins instead of a `shadowed` one. */
  shadowedBy?: string
  /** Earlier rules that changed the flags this one was checked with. */
  changedBy: string[]
  /** The flags the tree was checked with. */
  flags: string[]
  state: State
  tree: CheckNode
  states: Map<CheckNode, State>
  steps: Step[]
}

export interface Needed {
  leaf: Expression
  flags: string[]
}

export interface CheckInput extends Place {
  rules: Rule[]
  templates: Record<string, TemplateDef>
  flags: string[]
  /** Per rule whether a location of it covers the mail, `undefined` not known yet. */
  covered: (boolean | undefined)[]
  lookup: Lookup
}

export interface CheckResult {
  rules: RuleCheck[]
  /** The conditions without a result, by their `leafKey`. */
  missing: Map<string, Needed>
}

/** Every rule of the file against one mail. */
export function runCheck(input: CheckInput): CheckResult {
  const missing = new Map<string, Needed>()
  const lookup: Lookup = (leaf, flags) => {
    const found = input.lookup(leaf, flags)
    if (found === undefined) missing.set(leafKey(leaf, flags), { leaf, flags })
    return found
  }
  const checks = input.rules.map((rule, index): RuleCheck => {
    const tree = resolveExpression(rule.when, input.templates)
    const states = new Map<CheckNode, State>()
    const state = stateOf(tree, input.flags, lookup, states)
    return {
      index,
      name: rule.name,
      verdict: null,
      changedBy: [],
      flags: input.flags,
      state,
      tree,
      states,
      steps: [],
    }
  })

  const enabled = (index: number) => input.rules[index]!.enabled !== false
  const candidates = checks.filter(
    (check) => enabled(check.index) && input.covered[check.index] !== false,
  )
  const ran: RuleCheck[] = []
  let flags = input.flags
  /** A condition on the way is unknown, so who wins from here on is not known either. */
  let halted = false
  for (let round = 0; round < MAX_ROUNDS; round++) {
    let winner: RuleCheck | undefined
    for (const check of candidates) {
      const states = new Map<CheckNode, State>()
      const state = stateOf(check.tree, flags, lookup, states)
      if (state === null || (state && input.covered[check.index] === undefined)) halted = true
      else if (state) {
        winner = check
        if (!ran.includes(check)) Object.assign(check, { state, states, flags })
      }
      if (halted || winner) break
    }
    if (!winner || ran.some((item) => item.name === winner.name)) break
    const planned = planSteps(input.rules[winner.index]!.actions ?? [], flags, input)
    winner.steps = planned.steps
    winner.changedBy = flags === input.flags ? [] : ran.map((item) => item.name)
    winner.verdict = 'acts'
    ran.push(winner)
    flags = planned.flags
    const done = planned.steps.filter((item) => item.status === 'planned')
    if (done.length === 0 || done.some((item) => item.type === 'move')) break
  }

  for (const check of checks) {
    if (check.verdict !== null) continue
    if (!enabled(check.index)) check.verdict = 'disabled'
    else if (input.covered[check.index] === false) check.verdict = 'not_covered'
    else if (input.covered[check.index] === undefined) check.verdict = null
    else if (check.state === false) check.verdict = 'no_match'
    else if (check.state === true && ran[0]) {
      check.verdict = 'shadowed'
      check.shadowedBy = ran[0].name
    }
  }
  return { rules: checks, missing }
}
