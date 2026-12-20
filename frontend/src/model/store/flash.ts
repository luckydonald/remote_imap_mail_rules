/** What was just created from a mail and is highlighted for a moment. Part of the central store (`index.ts`), `../flash.ts` is how a component shows it. */

import { shallowRef, toRaw } from 'vue'

export const FLASH_MS = 1200

export function useFlashState() {
  /** A rule or a condition of the document, by identity. */
  const flashTarget = shallowRef<object | null>(null)
  let timer: ReturnType<typeof setTimeout> | undefined

  function flash(target: object): void {
    clearTimeout(timer)
    flashTarget.value = toRaw(target)
    timer = setTimeout(() => (flashTarget.value = null), FLASH_MS)
  }

  return { flashTarget, flash }
}
