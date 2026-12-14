<script setup>
import { computed, ref, watch } from 'vue'
import { Button, Select } from 'frappe-ui'
import { date } from './api'

const props = defineProps({ rows: Array, start: String, end: String })
const series = [
  { value: 'calls', label: 'Calls' }, { value: 'messages', label: 'Messages' },
  { value: 'followups', label: 'Follow-ups completed' }, { value: 'stages', label: 'Stage changes' },
]
const metric = ref('calls')
const selected = ref(null)
const dayMs = 86400000
const bins = computed(() => {
  const start = Date.parse(props.start)
  const end = Date.parse(props.end)
  if (!Number.isFinite(start) || !Number.isFinite(end)) return []
  const days = Math.floor((end - start) / dayMs) + 1
  const step = Math.ceil(days / 26)
  const points = new Map(props.rows.map(row => [row.day, Number(row[metric.value])]))
  const isoDate = offset => new Date(start + offset * dayMs).toISOString().slice(0, 10)
  const result = []
  for (let offset = 0; offset < days; offset += step) {
    const last = Math.min(offset + step, days) - 1
    let count = 0
    for (let current = offset; current <= last; current++) count += points.get(isoDate(current)) || 0
    const firstLabel = date(isoDate(offset))
    result.push({ key: isoDate(offset), count, label: offset === last ? firstLabel : `${firstLabel} – ${date(isoDate(last))}` })
  }
  return result
})
const total = computed(() => bins.value.reduce((sum, bin) => sum + bin.count, 0))
const maximum = computed(() => Math.max(1, ...bins.value.map(bin => bin.count)))
const point = computed(() => bins.value.find(bin => bin.key === selected.value))
watch([metric, () => props.start, () => props.end, () => props.rows], () => { selected.value = null })
</script>

<template>
  <section class="performance-panel" aria-labelledby="performance-activity-title">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <h3 id="performance-activity-title" class="text-lg font-semibold">Activity over time</h3>
      <Select v-model="metric" aria-label="Activity metric" :options="series" />
    </div>
    <div class="mt-4 flex items-baseline gap-2" aria-live="polite">
      <span class="text-2xl font-semibold tabular-nums">{{ point?.count ?? total }}</span>
      <span class="text-sm text-ink-gray-6">{{ point?.label || 'In this period' }}</span>
    </div>
    <div v-if="total" class="performance-bars" :style="{ gridTemplateColumns: `repeat(${bins.length}, minmax(0, 1fr))` }" aria-label="Activity by date">
      <Button variant="ghost" v-for="bin in bins" :key="bin.key" type="button" class="workspace-content-button" :aria-label="`${bin.label}, ${bin.count}`" :title="`${bin.label} · ${bin.count}`"
        :aria-pressed="selected === bin.key" @click="selected = selected === bin.key ? null : bin.key">
        <span class="trend-bar" :style="{ height: `${Math.max(2, bin.count / maximum * 100)}%` }" :class="{ 'empty-bar': !bin.count }" />
      </Button>
    </div>
    <p v-else class="grid h-24 place-items-center text-center text-sm text-ink-gray-6">No activity for this metric in the selected period.</p>
    <div class="mt-2 flex justify-between text-sm text-ink-gray-6"><span>{{ date(start) }}</span><span>{{ date(end) }}</span></div>
  </section>
</template>
