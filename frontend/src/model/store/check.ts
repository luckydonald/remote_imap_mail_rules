/**
 * The rule check against the open mail: which single conditions are known, asking the server only for the others.
 * Results are stored by the content of the condition, so moving or regrouping asks nothing and an edit asks for that one condition.
 */

import { computed, ref, shallowRef, toRaw, watch, type Ref } from 'vue'
import { checkLeaves, type CheckLocation, type LeafResult } from '../check-api'
import { leafKey, runCheck, type CheckResult, type Needed, type State } from '../check'
import type { MailContext } from '../fill-from-mail'
import { ApiError, describeError } from '../http'
import { useOnline } from '../online'
import type { Expression, Location, RuleFile } from '../types'

const DEBOUNCE = 500
/** Relative dates move on, so results do not live forever. */
const MAX_AGE = 5 * 60 * 1000
const BATCH = 500

interface Source {
  context: Ref<MailContext | null>
  fillContext: Ref<MailContext | null>
}

function locationOf(location: Location): CheckLocation {
  return {
    folder: String(location.folder ?? 'INBOX'),
    recursive: location.recursive === true,
  }
}

const locationKey = (location: CheckLocation): string =>
  JSON.stringify([location.folder, location.recursive])

export function useCheck(file: RuleFile, mail: Source) {
  const { isOnline } = useOnline()
  /** How many places show a result right now, nothing is asked without one. */
  const checkViews = ref(0)
  /** The open dialog: the list of rules (`rule: null`) or one of them. */
  const checkDialog = ref<{ rule: number | null } | null>(null)
  const checkError = ref('')
  const leaves = shallowRef(new Map<string, LeafResult>())
  const folders = shallowRef(new Map<string, boolean>())

  const target = computed<MailContext | null>(() => {
    if (checkViews.value === 0 || !isOnline.value) return null
    return checkDialog.value ? mail.context.value : mail.fillContext.value
  })
  /** Which mail the results belong to. */
  const identity = computed(() => {
    const context = target.value
    return context ? JSON.stringify([context.accountId, context.folder, context.detail.uid]) : null
  })

  /** Keys asked for and not answered yet, or answered with a failure. */
  let asked = new Set<string>()
  let current: string | null = null
  /** Counts the resets, so the same open conditions are asked again after one. */
  const generation = ref(0)
  let fresh = true
  let timer: ReturnType<typeof setTimeout> | undefined
  let expiry: ReturnType<typeof setTimeout> | undefined

  function forget(): void {
    clearTimeout(expiry)
    expiry = undefined
    asked = new Set()
    fresh = true
    checkError.value = ''
    generation.value++
    leaves.value = new Map()
    folders.value = new Map()
  }

  const lookup = (leaf: Expression, flags: string[]): State | undefined =>
    leaves.value.get(leafKey(leaf, flags))?.matched

  const checkResult = computed<CheckResult | null>(() => {
    const context = target.value
    if (!context) return null
    const account = context.accountId.toLowerCase()
    const covered = file.rules.map((rule) => {
      const own = rule.locations.filter(
        (location) => String(location.account_id).toLowerCase() === account,
      )
      const known = own.map((location) => folders.value.get(locationKey(locationOf(location))))
      if (known.includes(true)) return true
      return known.includes(undefined) ? undefined : false
    })
    return runCheck({
      rules: file.rules,
      templates: file.templates,
      flags: context.detail.flags,
      accountId: context.accountId,
      folder: context.folder,
      covered,
      lookup,
    })
  })

  /** What the server has not been asked for yet. */
  const wanted = computed(() => {
    const result = checkResult.value
    const context = target.value
    if (!result || !context) return null
    const account = context.accountId.toLowerCase()
    const locations = new Map<string, CheckLocation>()
    for (const rule of file.rules)
      for (const location of rule.locations) {
        if (String(location.account_id).toLowerCase() !== account) continue
        const item = locationOf(location)
        const key = locationKey(item)
        if (item.folder && !folders.value.has(key)) locations.set(key, item)
      }
    return { leaves: result.missing, locations }
  })

  async function send(): Promise<void> {
    const context = target.value
    const want = wanted.value
    const mine = identity.value
    if (!context || !want || mine === null) return
    const open = [...want.leaves].filter(([key]) => !asked.has(key))
    let places = [...want.locations].filter(([key]) => !asked.has(key))
    // One request per set of flags, and at most `BATCH` conditions in each.
    const groups = new Map<string, [string, Needed][]>()
    for (const entry of open) {
      const flags = JSON.stringify(entry[1].flags)
      groups.set(flags, [...(groups.get(flags) ?? []), entry])
    }
    const batches: [string, Needed][][] = []
    for (const group of groups.values())
      for (let at = 0; at < group.length; at += BATCH) batches.push(group.slice(at, at + BATCH))
    if (batches.length === 0 && places.length > 0) batches.push([])
    // All of them count as asked right away, the first answer must not send the later batches a second time.
    for (const [key] of [...open, ...places]) asked.add(key)
    for (const batch of batches) {
      const sent = places
      places = []
      const refresh = fresh
      fresh = false
      try {
        const answer = await checkLeaves({
          account_id: context.accountId,
          folder: context.folder,
          uid: context.detail.uid,
          leaves: Object.fromEntries(batch.map(([key, needed]) => [key, needed.leaf])),
          flags: batch[0]?.[1].flags ?? context.detail.flags,
          locations: sent.map(([, location]) => location),
          refresh,
        })
        if (mine !== identity.value) return
        leaves.value = new Map([...leaves.value, ...Object.entries(answer.leaves)])
        folders.value = new Map([
          ...folders.value,
          ...sent.map(([key], at): [string, boolean] => [key, answer.locations[at] === true]),
        ])
        checkError.value = ''
        expiry ??= setTimeout(forget, MAX_AGE)
      } catch (caught) {
        if (mine !== identity.value) return
        checkError.value =
          caught instanceof ApiError && caught.status === 404
            ? 'This mail is not there anymore.'
            : describeError(caught)
      }
    }
  }

  watch(
    identity,
    (value) => {
      // Closing every view keeps the results for the next one.
      if (value === null || value === current) return
      current = value
      forget()
    },
    { flush: 'sync' },
  )

  watch(
    () => {
      const want = wanted.value
      if (!want) return ''
      const open = [...want.leaves.keys(), ...want.locations.keys()].filter(
        (key) => !asked.has(key),
      )
      return open.length ? JSON.stringify([generation.value, ...open]) : ''
    },
    (open) => {
      clearTimeout(timer)
      // Nothing known yet: ask right away, the delay is for typing.
      if (open) timer = setTimeout(() => void send(), leaves.value.size === 0 ? 0 : DEBOUNCE)
    },
  )

  /** A view that shows results; call the returned function when it goes away. */
  function showCheck(): () => void {
    checkViews.value++
    return () => void checkViews.value--
  }

  function retryCheck(): void {
    forget()
  }

  /** The state of one block of the editor, `undefined` without a check. */
  const marks = computed(() => {
    const found = new Map<Expression, State>()
    for (const rule of checkResult.value?.rules ?? [])
      for (const [node, state] of rule.states) if (node.source) found.set(toRaw(node.source), state)
    return found
  })

  function checkMark(expression: Expression): State | undefined {
    return marks.value.get(toRaw(expression))
  }

  function checkLeaf(leaf: Expression, flags: string[]): LeafResult | undefined {
    return leaves.value.get(leafKey(leaf, flags))
  }

  return { checkDialog, checkError, checkResult, showCheck, retryCheck, checkMark, checkLeaf }
}
