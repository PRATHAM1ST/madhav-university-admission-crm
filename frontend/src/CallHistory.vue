<script setup>
import { computed, ref } from 'vue'
import { Badge, Button, Icon, Select, TextInput } from 'frappe-ui'
import { callDuration, date, tone } from './api'

const props = defineProps({ items: { type: Array, required: true }, manager: Boolean })
const emit = defineEmits(['open', 'inbound'])
const filters = [
  { value: 'all', label: 'All calls', matches: () => true },
  { value: 'active', label: 'In progress', matches: row => ['Queued', 'Dispatching', 'Accepted', 'Ringing', 'In Progress'].includes(row.state) },
  { value: 'wrap', label: 'Needs summary', matches: row => row.lead && row.call_log && !row.outcome && ['Completed', 'Busy', 'No Answer', 'Failed'].includes(row.state) },
  { value: 'unknown', label: 'Needs reconciliation', matches: row => row.state === 'Unknown' },
  { value: 'ready', label: 'Sample recordings', matches: row => row.recording === 'Ready' },
  { value: 'missed', label: 'Missed incoming calls', matches: row => row.direction === 'Incoming' && row.state === 'No Answer' },
]
const filter = ref('all')
const search = ref('')
const metrics = computed(() => filters.slice(1, 4).map((item, index) => ({
  ...item, count: props.items.filter(item.matches).length,
  icon: ['lucide-phone', 'lucide-clipboard-list', 'lucide-circle-alert'][index],
})))
const rows = computed(() => props.items.filter(row => {
  const query = search.value.trim().toLowerCase()
  return filters.find(item => item.value === filter.value).matches(row)
    && [row.lead_name, row.agent, row.outcome].some(value => value?.toLowerCase().includes(query) || !query)
}))
</script>

<template>
  <div class="mx-auto flex max-w-screen-xl flex-col gap-5">
    <header class="flex flex-wrap items-start justify-between gap-3">
      <div><h1 class="text-2xl font-semibold">Calls &amp; recordings</h1><p class="mt-1.5 text-ink-gray-6">Review recent calls, save counselling outcomes and listen to playback samples.</p></div>
      <Button v-if="manager" variant="outline" icon-left="lucide-phone-incoming" @click="emit('inbound')">Simulate inbound call</Button>
    </header>
    <section class="grid grid-cols-1 gap-2 sm:grid-cols-3" aria-label="Recent call counts">
      <Button variant="ghost" v-for="metric in metrics" :key="metric.value" type="button" class="workspace-content-button call-metric" :aria-pressed="filter === metric.value" @click="filter = filter === metric.value ? 'all' : metric.value">
        <span class="grid size-9 shrink-0 place-items-center rounded-8 bg-surface-gray-2"><Icon :name="metric.icon" class="size-4" /></span>
        <span><span class="block text-xl font-semibold tabular-nums">{{ metric.count }}</span><span class="block text-sm text-ink-gray-6">{{ metric.label }}</span></span>
      </Button>
    </section>
    <section class="overflow-hidden rounded-8 border border-outline-gray-2">
      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-outline-gray-2 p-3">
        <h2 class="font-semibold">Recent activity <span class="ml-1 font-normal text-ink-gray-6">({{ rows.length }})</span></h2>
        <div class="flex flex-wrap items-center gap-2">
          <TextInput v-model="search" type="search" aria-label="Search calls" placeholder="Applicant, counsellor or outcome">
            <template #prefix><Icon name="lucide-search" class="size-4 text-ink-gray-5" /></template>
          </TextInput>
          <Select v-model="filter" aria-label="Filter calls" :options="filters.map(({ value, label }) => ({ value, label }))" />
        </div>
      </div>
      <ul v-if="rows.length" class="divide-y divide-outline-gray-1 md:hidden">
        <li v-for="item in rows" :key="item.id" class="grid gap-2 p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <a v-if="item.lead" class="font-semibold hover:underline" :href="`#/lead/${item.lead}`">{{ item.lead_name }}</a>
            <span v-else class="font-semibold">{{ item.lead_name }}</span>
            <Badge :label="item.state === 'In Progress' ? 'Connected' : item.state" :theme="tone(item.state)" />
          </div>
          <div class="text-sm text-ink-gray-6">{{ item.direction }} · {{ date(item.creation, true) }} IST<span v-if="item.agent"> · {{ item.agent }}</span></div>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="text-sm">{{ item.outcome || item.route || callDuration(item.duration) }}</span>
            <Button variant="outline" size="sm" :aria-label="`Review call for ${item.lead_name}`" @click="emit('open', item)">Review call</Button>
          </div>
        </li>
      </ul>
      <div v-if="rows.length" class="workspace-table hidden md:block">
        <table>
          <thead><tr><th>Applicant</th><th>Status</th><th>Outcome</th><th>Duration</th><th>Recording</th><th><span class="sr-only">Open call</span></th></tr></thead>
          <tbody>
            <tr v-for="item in rows" :key="item.id">
              <td><div class="flex items-center gap-2"><Icon :name="item.direction === 'Incoming' ? 'lucide-phone-incoming' : 'lucide-phone-outgoing'" class="size-4 text-ink-gray-6" /><a v-if="item.lead" class="font-medium hover:underline" :href="`#/lead/${item.lead}`">{{ item.lead_name }}</a><span v-else>{{ item.lead_name }}</span></div><div class="mt-1 pl-6 text-sm text-ink-gray-6">{{ date(item.creation, true) }} IST<span v-if="item.agent"> · {{ item.agent }}</span></div></td>
              <td><Badge :label="item.state === 'In Progress' ? 'Connected' : item.state" :theme="tone(item.state)" /></td>
              <td>{{ item.outcome || item.route || '—' }}</td>
              <td class="tabular-nums">{{ callDuration(item.duration) }}</td>
              <td><Badge :label="item.recording === 'Ready' ? 'Sample ready' : item.recording" :theme="tone(item.recording)" /></td>
              <td class="text-right"><Button variant="outline" size="sm" :aria-label="`Review call for ${item.lead_name}`" @click="emit('open', item)">Review call</Button></td>
            </tr>
          </tbody>
        </table>
      </div>
      <div v-else class="grid justify-items-center gap-2 px-4 py-12 text-center text-ink-gray-6"><Icon name="lucide-phone" class="size-6" /><p>{{ items.length ? 'No calls match this view.' : 'Open a lead to start a call simulation.' }}</p></div>
    </section>
  </div>
</template>
