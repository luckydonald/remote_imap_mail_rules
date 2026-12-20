/** Highlights a component while what it shows is the store's `flashTarget`, scrolling it into view. */

import { computed, toRaw, watch, type Ref } from 'vue'
import { useStore } from './store'

export function useFlash(element: Ref<HTMLElement | null>, shown: () => object | undefined) {
  const store = useStore()
  const flashing = computed(() => {
    const own = shown()
    return own !== undefined && store.flashTarget === toRaw(own)
  })
  watch(
    () => (flashing.value ? element.value : null),
    // Not there in jsdom.
    (target) => target?.scrollIntoView?.({ block: 'center', behavior: 'smooth' }),
    { flush: 'post', immediate: true },
  )
  return flashing
}
