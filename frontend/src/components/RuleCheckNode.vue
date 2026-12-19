<script setup lang="ts">
/** One block of the rule check tree: a group with what it needs and got, or a condition with what the mail has. */
import { computed } from 'vue'
import { typeLabels } from '@/model/catalog'
import type { CheckNode, State } from '@/model/check'
import { mark, markClass } from '@/model/check-text'
import { describeExpression } from '@/model/fill-from-mail'
import { useStore } from '@/model/store'

const props = defineProps<{
  node: CheckNode
  states: Map<CheckNode, State>
  flags: string[]
  /** Whether this block is part of why the block around it came out as it did. */
  deciding: boolean
}>()
const store = useStore()

const state = computed(() => props.states.get(props.node) ?? null)
const children = computed<CheckNode[]>(() => {
  const { node } = props
  if (node.kind === 'all' || node.kind === 'any') return node.children
  return node.kind === 'not' ? [node.child] : []
})
const result = computed(() =>
  props.node.kind === 'leaf' ? store.checkLeaf(props.node.leaf, props.flags) : undefined,
)
const summary = computed(() => {
  const { node } = props
  if (node.kind === 'not') return 'the opposite of what is inside'
  if (node.kind !== 'all' && node.kind !== 'any') return ''
  const hits = node.children.filter((child) => props.states.get(child) === true).length
  const need = node.kind === 'all' ? 'needs all' : 'needs one'
  return `${need}, ${hits} of ${node.children.length} match`
})

/** A group is explained by the children that came out like itself; a `not` always by its child. */
function decides(child: CheckNode): boolean {
  if (props.node.kind === 'not') return true
  return (props.states.get(child) ?? null) === state.value
}

function when(text: string): string {
  const date = new Date(text)
  return Number.isNaN(date.getTime()) ? text : date.toLocaleString()
}
</script>

<template>
  <div class="check-node" :class="[`kind-${node.kind}`, markClass(state), { deciding }]">
    <p v-for="(label, i) in node.templates" :key="i" class="check-template">
      template <strong>{{ label.ref }}</strong
      ><template v-if="Object.keys(label.variables).length">
        ({{
          Object.entries(label.variables)
            .map(([name, value]) => `${name} = ${Array.isArray(value) ? value.join(', ') : value}`)
            .join(', ')
        }})</template
      >
    </p>
    <details v-if="children.length" :open="deciding">
      <summary>
        <span class="check-mark" :class="markClass(state)">{{ mark(state) }}</span>
        <strong>{{ typeLabels[node.kind as 'all' | 'any' | 'not'] }}</strong>
        <span class="check-summary">{{ summary }}</span>
      </summary>
      <RuleCheckNode
        v-for="(child, i) in children"
        :key="i"
        :node="child"
        :states="states"
        :flags="flags"
        :deciding="deciding && decides(child)"
      />
    </details>
    <template v-else-if="node.kind === 'leaf'">
      <div class="check-leaf">
        <span class="check-mark" :class="markClass(state)">{{ mark(state) }}</span>
        <code>{{ describeExpression(node.leaf) }}</code>
      </div>
      <div v-if="result" class="check-actual">
        <span v-if="result.error" class="error">{{ result.error }}</span>
        <span v-else-if="result.missing">The mail has no such field.</span>
        <template v-else>
          The mail has:
          <span v-for="(value, i) in result.values" :key="i" class="check-value">
            <span v-if="value.hit !== null" :class="value.hit ? 'yes' : 'no'">{{
              value.hit ? '✓' : '✗'
            }}</span>
            {{ value.text || '(empty)' }}
          </span>
          <span v-if="result.more">and {{ result.more }} more</span>
        </template>
        <div v-if="result.expected.length">
          Compared with {{ result.expected.map(when).join(' and ') }}.
        </div>
      </div>
    </template>
    <div v-else class="check-leaf">
      <span class="check-mark unknown">…</span>
      This block is incomplete: a template or one of its variables is missing.
    </div>
  </div>
</template>
