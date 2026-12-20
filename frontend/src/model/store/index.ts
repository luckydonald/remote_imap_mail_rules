/**
 * The one central store of the frontend, one `defineStore` for everything about rules and mails.
 * Its parts are plain functions in their own files that return refs and functions, spread in here:
 * `rules.ts` (the rule editor's document), `mail.ts` (the mail browser), `prefs.ts` (view settings), `clipboard.ts` (cut and paste of rule blocks), `check.ts` (the rule check), `flash.ts` (highlighting what was just created) and `menu.ts` (the shared dropdown slot).
 * Components call `useStore()` directly, no provide/inject and no second store.
 */

import { defineStore } from 'pinia'
import { reactive } from 'vue'
import { useAddToRule } from './add-to-rule'
import { useCheck } from './check'
import { useClipboard } from './clipboard'
import { useFlashState } from './flash'
import { useMail } from './mail'
import { useMenus } from './menu'
import { usePrefs } from './prefs'
import { emptyFile, useRules } from './rules'
import { useTemplateHints } from './template-hints'

export type { Pane, Place } from './mail'

export const useStore = defineStore('app', () => {
  const prefs = usePrefs()
  const file = reactive(emptyFile())
  const hints = useTemplateHints(file)
  const mail = useMail(prefs)
  return {
    ...useRules(file, hints.refreshTemplateHints),
    ...hints,
    ...mail,
    ...useCheck(file, mail),
    ...prefs,
    ...useClipboard(prefs),
    ...useMenus(),
    ...useAddToRule(),
    ...useFlashState(),
  }
})

export type Store = ReturnType<typeof useStore>
