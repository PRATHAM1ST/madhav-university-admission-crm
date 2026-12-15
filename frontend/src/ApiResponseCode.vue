<script setup>
import { computed } from 'vue'

const props = defineProps({ text: String, json: Boolean })

const tokens = computed(() => {
  if (!props.json) return [{ value: props.text }]

  const result = []
  let offset = 0
  const pattern = /(?<key>"(?:\\.|[^"\\])*")(?=\s*:)|(?<string>"(?:\\.|[^"\\])*")|(?<number>-?\d+(?:\.\d+)?(?:e[+-]?\d+)?)|(?<literal>\b(?:true|false|null)\b)|(?<punctuation>[{}\[\],:])/gi
  for (const match of props.text.matchAll(pattern)) {
    if (match.index > offset) result.push({ value: props.text.slice(offset, match.index) })
    const kind = Object.keys(match.groups).find(key => match.groups[key] !== undefined)
    result.push({ value: match[0], kind })
    offset = match.index + match[0].length
  }
  if (offset < props.text.length) result.push({ value: props.text.slice(offset) })
  return result
})
</script>

<template>
  <pre tabindex="0" aria-label="Response body" class="response-code max-h-80 overflow-auto rounded-6 border border-outline-gray-2 bg-surface-gray-1 p-3 text-xs leading-5"><code><span v-for="(token, index) in tokens" :key="index" :class="token.kind && 'json-' + token.kind">{{ token.value }}</span></code></pre>
</template>

<style scoped>
.response-code {
  font-family: Consolas, 'Liberation Mono', monospace;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.json-key { color: #0451a5; }
.json-string { color: #a31515; }
.json-number { color: #098658; }
.json-literal { color: #643ab0; }
.json-punctuation { color: var(--ink-gray-6); }
</style>
