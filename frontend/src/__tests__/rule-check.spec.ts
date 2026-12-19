import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import RuleCheckNode from '@/components/RuleCheckNode.vue'
import { leafKey, resolveExpression, runCheck, stateOf, type CheckNode } from '@/model/check'
import { mark, markClass, verdictLabel, verdictText } from '@/model/check-text'
import type { CheckRequest } from '@/model/check-api'
import { useStore } from '@/model/store'
import type { Expression, Rule, TemplateDef } from '@/model/types'

const ACCOUNT = '6f1c1d0e-5a52-4f6c-9a4e-0f7a6b2f3a11'

const subject = (value: string): Expression => ({
  type: 'text',
  field: 'subject',
  operator: 'contains',
  value,
})
const rule = (name: string, when: Expression, extra: Partial<Rule> = {}): Rule => ({
  name,
  locations: [{ account_id: ACCOUNT }],
  when,
  actions: [{ type: 'flag' }],
  ...extra,
})

function check(rules: Rule[], known: Record<string, boolean>, covered?: (boolean | undefined)[]) {
  return runCheck({
    rules,
    templates: {},
    flags: [],
    accountId: ACCOUNT,
    folder: 'INBOX',
    covered: covered ?? rules.map(() => true),
    lookup: (leaf) => known[(leaf as { value: string }).value],
  })
}

describe('rule check logic', () => {
  it('decides a group as soon as one child decides it', () => {
    const known: Record<string, boolean> = { yes: true, no: false }
    const state = (expr: Expression) =>
      stateOf(resolveExpression(expr, {}), [], (leaf) => known[(leaf as { value: string }).value])
    const [yes, no, open] = [subject('yes'), subject('no'), subject('open')]
    expect(state({ type: 'all', conditions: [open, no] })).toBe(false)
    expect(state({ type: 'all', conditions: [open, yes] })).toBeNull()
    expect(state({ type: 'any', conditions: [open, yes] })).toBe(true)
    expect(state({ type: 'any', conditions: [open, no] })).toBeNull()
    expect(state({ type: 'not', condition: open })).toBeNull()
  })

  it('leaves broken templates and unbound variables unknown', () => {
    const templates: Record<string, TemplateDef> = {
      loop: {
        type: 'template',
        defaults: {},
        content: { type: 'template', ref: 'loop', variables: {} },
      },
      open: {
        type: 'template',
        defaults: { word: 'x' },
        content: {
          type: 'text',
          field: 'subject',
          operator: 'in',
          value: [{ var: 'word' }],
        } as unknown as Expression,
      },
    }
    const kind = (ref: string, variables = {}) =>
      resolveExpression({ type: 'template', ref, variables }, templates).kind
    expect(kind('missing')).toBe('unknown')
    expect(kind('loop')).toBe('unknown')
    expect(kind('open')).toBe('leaf')
    // An outer variable that is not there hides the default.
    expect(kind('open', { word: { var: 'nothing' } })).toBe('unknown')
    expect(resolveExpression(subject({ var: 'x' } as unknown as string), {}).kind).toBe('unknown')
  })

  it('binds lists of variables, and keeps an incomplete block unknown', () => {
    const templates: Record<string, TemplateDef> = {
      list: {
        type: 'template',
        defaults: {},
        content: {
          type: 'text',
          field: 'subject',
          operator: 'in',
          value: { var: 'words' },
        },
      },
    }
    const node = resolveExpression(
      { type: 'template', ref: 'list', variables: { words: ['a', 'b'] } },
      templates,
    )
    expect(node).toMatchObject({ leaf: { value: ['a', 'b'] } })
    const broken = resolveExpression({ type: 'template', ref: 'gone', variables: {} }, {})
    expect(stateOf(broken, [], () => true)).toBeNull()
    expect(leafKey({ type: 'x', value: [undefined] } as unknown as Expression, [])).toContain(
      'null',
    )
  })

  it('does not swallow other errors while filling templates', () => {
    const broken = {
      type: 'text',
      get value(): string {
        throw new Error('boom')
      },
    } as unknown as Expression
    expect(() => resolveExpression(broken, {})).toThrow('boom')
  })

  it('keys flag conditions by the flags and others by content only', () => {
    const seen: Expression = { type: 'bool', field: 'seen', value: true }
    expect(leafKey(seen, ['b', 'a'])).toBe(leafKey(seen, ['a', 'b']))
    expect(leafKey(seen, ['a'])).not.toBe(leafKey(seen, []))
    expect(leafKey(subject('a'), ['a'])).toBe(
      leafKey({ value: 'a', operator: 'contains', field: 'subject', type: 'text' }, []),
    )
    expect(leafKey({ type: 'presence', header: 'x', value: undefined }, ['zzz'])).not.toContain(
      'zzz',
    )
  })

  it('does not name a winner while an earlier rule is unknown', () => {
    const result = check([rule('open', subject('open')), rule('yes', subject('yes'))], {
      yes: true,
    })
    expect(result.rules.map((item) => item.verdict)).toEqual([null, null])
    expect(result.missing.size).toBe(1)
  })

  it('waits for the folder of a rule', () => {
    const rules = [rule('a', subject('yes')), rule('b', subject('no'))]
    const result = check(rules, { yes: true, no: false }, [undefined, undefined])
    expect(result.rules.map((item) => item.verdict)).toEqual([null, null])
  })

  it('words every verdict', () => {
    const known = { yes: true, no: false }
    const texts = [
      ...check([rule('a', subject('yes')), rule('b', subject('yes'))], known).rules,
      ...check([rule('c', subject('yes'), { actions: undefined })], known).rules,
      ...check([rule('d', subject('no'))], known).rules,
      ...check([rule('e', subject('yes'), { enabled: false })], known).rules,
      ...check([rule('f', subject('open'), { enabled: false })], known).rules,
      ...check([rule('g', subject('no'))], known, [false]).rules,
      ...check([rule('h', subject('open'))], known, [false]).rules,
      ...check([rule('i', subject('open'))], known).rules,
    ].map((item) => `${verdictLabel(item.verdict)}: ${verdictText(item)}`)
    expect(texts).toEqual([
      'matches: Matches, it would flag.',
      'shadowed: Matches, but the earlier rule "a" wins.',
      'matches: Matches, but the rule has no actions.',
      'does not match: Does not match.',
      'disabled: The rule is disabled. Its conditions match.',
      'disabled: The rule is disabled.',
      'other folder: The rule does not look at this folder. Its conditions do not match.',
      'other folder: The rule does not look at this folder.',
      'checking…: Checking…',
    ])
    expect([true, false, null].map((state) => `${mark(state)} ${markClass(state)}`)).toEqual([
      '✓ yes',
      '✗ no',
      '… unknown',
    ])
  })
})

describe('rule check in the store', () => {
  let requests: CheckRequest[]
  let status: number

  beforeEach(() => {
    vi.useFakeTimers()
    localStorage.clear()
    setActivePinia(createPinia())
    requests = []
    status = 200
    vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
      if (url !== '/api/dry-run/check') return new Response('{}', { status: 404 })
      const body = JSON.parse(String(init?.body)) as CheckRequest
      requests.push(body)
      if (status !== 200) return new Response('{"detail": "No such message."}', { status })
      return Response.json({
        flags: [],
        leaves: Object.fromEntries(
          Object.entries(body.leaves).map(([key, leaf]) => [
            key,
            {
              matched: (leaf as { value: string }).value === 'yes',
              missing: false,
              values: [],
              more: 0,
              expected: [],
              error: null,
            },
          ]),
        ),
        locations: body.locations.map(() => true),
      })
    })
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  function setup() {
    const store = useStore()
    store.file.rules.push(
      rule('first', { type: 'any', conditions: [subject('no'), subject('no2')] }),
      rule('second', { type: 'all', conditions: [subject('yes'), subject('no')] }),
    )
    store.active = true
    store.accountId = ACCOUNT
    store.folder = 'INBOX'
    store.detail = { uid: 7, flags: [], subject: 'x' } as never
    store.view = { kind: 'rule', index: 0 }
    return store
  }

  async function settle() {
    await vi.advanceTimersByTimeAsync(600)
    await flushPromises()
  }

  const asked = (at: number) =>
    Object.values(requests[at]!.leaves).map((leaf) => (leaf as { value: string }).value)

  it('asks for nothing until something shows the result', async () => {
    const store = setup()
    await settle()
    expect(requests).toHaveLength(0)
    expect(store.checkResult).toBeNull()
  })

  it('asks for each condition once, and after an edit only for the edited one', async () => {
    const store = setup()
    const release = store.showCheck()
    await settle()
    expect(requests).toHaveLength(1)
    expect(asked(0)).toEqual(['no', 'no2', 'yes'])
    expect(requests[0]).toMatchObject({ refresh: true, uid: 7, locations: [{ folder: 'INBOX' }] })
    const [first, second] = store.file.rules as [Rule, Rule]
    expect(store.checkMark(second.when)).toBe(false)

    // Regrouping and reordering need no request.
    const group = first.when as { type: string; conditions: Expression[] }
    group.type = 'all'
    group.conditions.reverse()
    store.file.rules.reverse()
    await settle()
    expect(requests).toHaveLength(1)

    // An edit asks for that condition only, and the groups above follow.
    const edited = (store.file.rules[0]!.when as { conditions: { value: string }[] }).conditions
    edited[1]!.value = 'yes2'
    await settle()
    expect(requests).toHaveLength(2)
    expect(asked(1)).toEqual(['yes2'])
    expect(requests[1]!.refresh).toBe(false)
    release()
    expect(store.checkResult).toBeNull()
  })

  it('shows a failure and tries again when asked to', async () => {
    const store = setup()
    status = 404
    store.showCheck()
    await settle()
    expect(store.checkError).toBe('This mail is not there anymore.')
    await settle()
    expect(requests).toHaveLength(1)
    status = 200
    store.retryCheck()
    await settle()
    expect(store.checkError).toBe('')
    expect(store.checkResult!.rules.map((item) => item.verdict)).toEqual(['no_match', 'no_match'])
  })

  it('starts over for another mail', async () => {
    const store = setup()
    store.showCheck()
    await settle()
    store.detail = { uid: 8, flags: [], subject: 'y' } as never
    await settle()
    expect(requests.map((item) => [item.uid, item.refresh])).toEqual([
      [7, true],
      [8, true],
    ])
  })

  it('opens the branches that decide the outcome', () => {
    setup()
    const node = resolveExpression(
      { type: 'all', conditions: [{ type: 'not', condition: subject('yes') }, subject('no')] },
      {},
    )
    const states = new Map<CheckNode, boolean | null>()
    stateOf(node, [], (leaf) => (leaf as { value: string }).value === 'yes', states)
    const wrapper = mount(RuleCheckNode, { props: { node, states, flags: [], deciding: true } })
    expect(wrapper.text()).toContain('needs all, 0 of 2 match')
    expect(wrapper.findAll('.check-node.deciding')).toHaveLength(4)
    expect(wrapper.find('details').attributes('open')).toBeDefined()
  })
})
