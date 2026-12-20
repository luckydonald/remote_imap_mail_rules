<script setup lang="ts">
import { computed, toRaw, useTemplateRef, watch } from 'vue'
import { useStore } from '@/model/store'

const store = useStore()

const list = useTemplateRef<HTMLUListElement>('list')
/** The entry of a rule that was just created, `-1` without one. */
const flashed = computed(() =>
  store.file.rules.findIndex((rule) => toRaw(rule) === store.flashTarget),
)
watch(
  // The element, not the index: coming from another screen the list is not there yet.
  () => (flashed.value < 0 ? null : list.value?.children[flashed.value]),
  // Not there in jsdom.
  (entry) => entry?.scrollIntoView?.({ block: 'center', behavior: 'smooth' }),
  { flush: 'post', immediate: true },
)

function problemCount(index: number): number {
  return store.problems.filter((problem) => problem.rule === index).length
}

function isActive(index: number): boolean {
  return store.view.kind === 'rule' && store.view.index === index
}
</script>

<template>
  <nav class="rule-list" aria-label="Rules">
    <h2>Rules</h2>
    <ul ref="list">
      <li
        v-for="(rule, index) in store.file.rules"
        :key="index"
        :class="{
          active: isActive(index),
          disabled: rule.enabled === false,
          flash: flashed === index,
        }"
      >
        <button type="button" class="select" @click="store.view = { kind: 'rule', index }">
          <span class="name">{{ rule.name || '(unnamed)' }}</span>
          <span
            v-if="problemCount(index) > 0"
            class="badge error"
            :title="`${problemCount(index)} problems`"
            >{{ problemCount(index) }}</span
          >
          <span v-if="rule.enabled === false" class="badge">off</span>
        </button>
        <span v-if="isActive(index)" class="tools">
          <button
            type="button"
            class="ghost"
            title="Move up"
            :disabled="index === 0"
            @click="store.moveRule(index, -1)"
          >
            ↑
          </button>
          <button
            type="button"
            class="ghost"
            title="Move down"
            :disabled="index === store.file.rules.length - 1"
            @click="store.moveRule(index, 1)"
          >
            ↓
          </button>
          <button type="button" class="ghost" title="Duplicate" @click="store.duplicateRule(index)">
            ⧉
          </button>
          <button
            type="button"
            class="ghost danger"
            title="Delete"
            @click="store.removeRule(index)"
          >
            ✕
          </button>
        </span>
      </li>
    </ul>
    <button type="button" class="add" @click="store.addRule()">+ New rule</button>
    <h2>File</h2>
    <ul>
      <li :class="{ active: store.view.kind === 'templates' }">
        <button type="button" class="select" @click="store.view = { kind: 'templates' }">
          <span class="name">Templates</span>
          <span class="badge">{{ Object.keys(store.file.templates).length }}</span>
          <span
            v-if="store.hintedConditionCount > 0"
            class="badge ok"
            :title="`${store.hintedConditionCount} conditions could use a template`"
          >
            {{ store.hintedConditionCount }}
          </span>
        </button>
      </li>
      <li :class="{ active: store.view.kind === 'yaml' }">
        <button type="button" class="select" @click="store.view = { kind: 'yaml' }">
          <span class="name">YAML</span>
          <span v-if="store.problems.length > 0" class="badge error">{{
            store.problems.length
          }}</span>
        </button>
      </li>
    </ul>
  </nav>
</template>
