/** Making a rule or a condition from the open mail, then showing it in the editor, highlighted. */

import { useRouter } from 'vue-router'
import { appendCondition, conditionFor, type MailContext } from './fill-from-mail'
import { personLabel } from './mail-format'
import { useStore } from './store'
import type { Expression } from './types'
import { locationOfView } from '@/router'

export interface InsertPlace {
  ruleIndex: number
  path: number[]
  index: number
}

export function useMailRules() {
  const store = useStore()
  const router = useRouter()

  function show(ruleIndex: number, created: object): void {
    store.checkDialog = null
    store.fillDetached = false
    store.view = { kind: 'rule', index: ruleIndex }
    store.flash(created)
    void router.push(locationOfView(store.view))
  }

  function newRuleFromMail({ detail, accountId, folder }: MailContext): void {
    const condition = conditionFor('from', { detail, accountId, folder }, 'address')
    store.addRule()
    const index = store.file.rules.length - 1
    const created = store.file.rules[index]
    if (!created) return
    created.name = `From ${personLabel(detail.sender)}`
    created.locations = [{ account_id: accountId, folder, recursive: false }]
    if (condition) created.when = { type: 'all', conditions: [condition] }
    show(index, created)
  }

  function insertCondition(added: Expression, place: InsertPlace): void {
    const target = store.file.rules[place.ruleIndex]
    if (!target) return
    target.when = appendCondition(target.when, added, place.path, place.index)
    show(place.ruleIndex, added)
  }

  return { newRuleFromMail, insertCondition }
}
