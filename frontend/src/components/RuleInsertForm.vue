<script setup lang="ts">
/** What to add from a mail (a condition or a template use) and the place in a rule it goes to. */
import { computed, ref } from 'vue'
import { addressFields, boolFields, dateFields, numberFields, textFields } from '@/model/catalog'
import {
  conditionFor,
  granularities,
  templateUseFor,
  type MailContext,
} from '@/model/fill-from-mail'
import { useMailRules, type InsertPlace } from '@/model/mail-rules'
import { useStore } from '@/model/store'
import RuleIndex from './RuleIndex.vue'
import RuleInsertPicker from './RuleInsertPicker.vue'

/** `rule`: the index of the only rule to add to; without it the rules are listed first. */
const props = defineProps<{ context: MailContext; rule?: number }>()
const store = useStore()
const { insertCondition } = useMailRules()

/** The rule whose places are shown (second step); `null` shows the list of rules. A lone rule needs no list. */
const pickedRule = ref<number | null>(null)
const shownRule = computed(
  () => props.rule ?? (store.file.rules.length === 1 ? 0 : pickedRule.value),
)

const templateNames = computed(() => Object.keys(store.file.templates))
const chosenTemplate = computed(() =>
  templateNames.value.includes(store.addToRuleTemplate)
    ? store.addToRuleTemplate
    : templateNames.value[0],
)
const templateUse = computed(() => {
  const ref = chosenTemplate.value
  const def = ref === undefined ? undefined : store.file.templates[ref]
  return ref === undefined || !def ? null : templateUseFor(ref, def, props.context)
})
const filledVariables = computed(() => Object.entries(templateUse.value?.variables ?? {}))

const fields = computed(() =>
  [...addressFields, ...textFields, ...numberFields, ...dateFields, ...boolFields].filter(
    (name) => conditionFor(name, props.context) !== null,
  ),
)
const chosen = computed(() =>
  fields.value.includes(store.addToRuleField) ? store.addToRuleField : fields.value[0],
)
const isAddress = computed(() => chosen.value !== undefined && addressFields.includes(chosen.value))

function addTo(place: InsertPlace): void {
  const condition =
    store.addToRuleKind === 'template'
      ? templateUse.value
      : chosen.value
        ? conditionFor(chosen.value, props.context, store.addToRuleGranularity)
        : null
  if (condition) insertCondition(condition, place)
}
</script>

<template>
  <label>
    Add
    <select v-model="store.addToRuleKind" aria-label="Kind of condition">
      <option value="condition">Condition</option>
      <option value="template" :disabled="templateNames.length === 0">Template</option>
    </select>
  </label>
  <label v-if="store.addToRuleKind === 'template'">
    Template
    <select
      :value="chosenTemplate"
      aria-label="Template"
      @change="store.addToRuleTemplate = ($event.target as HTMLSelectElement).value"
    >
      <option v-for="name in templateNames" :key="name" :value="name">{{ name }}</option>
    </select>
  </label>
  <div v-if="store.addToRuleKind === 'template'" class="template-fill">
    <template v-if="filledVariables.length">
      Filled from the mail:
      <ul class="template-fill-list">
        <li v-for="[name, value] in filledVariables" :key="name">
          <code>{{ name }} = {{ Array.isArray(value) ? value.join(', ') : value }}</code>
        </li>
      </ul>
    </template>
    <template v-else>Nothing to fill from this mail, the defaults apply.</template>
  </div>
  <label v-if="store.addToRuleKind === 'condition'">
    Field
    <select v-model="store.addToRuleField">
      <option v-for="item in fields" :key="item" :value="item">{{ item }}</option>
    </select>
  </label>
  <label v-if="store.addToRuleKind === 'condition' && isAddress">
    Part of the address
    <select v-model="store.addToRuleGranularity">
      <option v-for="item in granularities" :key="item.value" :value="item.value">
        {{ item.label }}
      </option>
    </select>
  </label>
  <h4 class="pick-title">Click where it should go</h4>
  <RuleIndex v-if="shownRule === null" :rules="store.file.rules" @open="pickedRule = $event" />
  <template v-else>
    <button
      v-if="rule === undefined && store.file.rules.length > 1"
      type="button"
      class="ghost back-to-rules"
      @click="pickedRule = null"
    >
      ‹ All rules
    </button>
    <RuleInsertPicker :rules="store.file.rules" :only="shownRule" @pick="addTo" />
  </template>
</template>
