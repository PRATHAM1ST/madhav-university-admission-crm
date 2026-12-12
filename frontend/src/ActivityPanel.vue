<script setup>
import { computed, inject, onBeforeUnmount, ref, watch } from 'vue'
import { Badge, Button, Icon, Select, TextInput } from 'frappe-ui'
import { call, date, plain } from './api'
import { workspaceContext } from './leadWorkspace'

const { detail, action, openPanel } = inject(workspaceContext)
const kinds = {
  WhatsApp: ['message-circle', 'whatsapp'], SMS: ['message-square', 'sms'], Call: ['phone', 'calling'],
  Note: ['sticky-note', 'notes'], Task: ['calendar-check', 'tasks'], Assignment: ['user-round', 'applicant'],
  Consent: ['shield-check', 'applicant'], Stage: ['signpost', 'applicant'], Campaign: ['send', null],
  'Provider event': ['activity', null],
}
const kind = ref('')
const actor = ref('')
const start = ref('')
const end = ref('')
const rows = ref([])
const cursor = ref(null)
const visibleLimit = ref(6)
const busy = ref(false)
const error = ref('')
const revision = computed(() => JSON.stringify([
  detail.value.lead.modified, detail.value.endpoints.map(row => [row.mapping_status, row.consent?.occurred_at]),
  ...detail.value.outbox.map(row => [row.name, row.state]), ...detail.value.incoming.map(row => row.name),
  ...detail.value.notes.map(row => row.name), ...detail.value.tasks.map(row => row.name),
  ...detail.value.calls.items.map(row => [row.id, row.state, row.outcome]),
]))
let request = 0
let timer

async function load(more = false) {
  const current = ++request
  busy.value = true
  error.value = ''
  try {
    const result = await call('activity.timeline', { lead: detail.value.lead.name, kind: kind.value, actor: actor.value,
      start: start.value, end: end.value, before: more ? cursor.value : '' })
    if (request !== current) return
    rows.value = more ? [...rows.value, ...result.items] : result.items
    cursor.value = result.before
  } catch (err) {
    if (request === current) error.value = err.message
  } finally {
    if (request === current) busy.value = false
  }
}

async function showMore() {
  if (visibleLimit.value >= rows.value.length && cursor.value) await load(true)
  visibleLimit.value += 6
}

watch(revision, () => load(), { immediate: true })
watch([kind, actor, start, end], () => {
  request++
  visibleLimit.value = 6
  clearTimeout(timer)
  timer = setTimeout(load, 250)
})
onBeforeUnmount(() => { request++; clearTimeout(timer) })

function relative(value) {
  const normalized = value.replace(' ', 'T').replace(/\.\d+$/, '')
  const seconds = (new Date(normalized + '+05:30').getTime() - Date.now()) / 1000
  if (!Number.isFinite(seconds)) return ''
  const units = [[60, 'second'], [3600, 'minute'], [86400, 'hour'], [Infinity, 'day']]
  const i = units.findIndex(([size]) => Math.abs(seconds) < size)
  return new Intl.RelativeTimeFormat('en', { numeric: 'auto' }).format(Math.round(seconds / (i ? units[i - 1][0] : 1)), units[i][1])
}

function follow(row) {
  if (row.kind === 'Call') {
    const record = detail.value.calls.items.find(call => call.id === row.document || call.call_log === row.call_log)
    if (record) { action('call', record); return }
  }
  let panel = kinds[row.kind][1]
  if (row.kind === 'Consent' || row.kind === 'Provider event') {
    panel = { Voice: 'calling', WhatsApp: 'whatsapp', SMS: 'sms' }[row.origin] || panel
  }
  if (panel) openPanel(panel)
}

function linkLabel(row) {
  if (row.kind === 'Campaign') return 'Campaigns'
  if (row.kind === 'Provider event') return 'Open communication'
  return `Open ${row.kind.toLowerCase()}`
}
</script>

<template>
  <section aria-label="Applicant activity timeline">
    <div class="lead-activity-filters">
      <div class="flex min-w-0 flex-wrap gap-2">
        <Select v-model="kind" aria-label="Activity type" :options="[{ label: 'All activity', value: '' }, ...Object.keys(kinds)]" />
        <TextInput v-model="actor" class="min-w-24 flex-1" aria-label="Activity actor" placeholder="Filter by actor" />
      </div>
      <details class="lead-date-filters" :class="{ 'lead-date-filters-applied': start || end }">
        <summary>Date range<span v-if="start || end" class="sr-only"> applied</span></summary>
        <div class="mt-2 flex flex-wrap items-center gap-2 text-xs">
          <label class="flex items-center gap-1">From <input v-model="start" type="date" class="rounded-8 border-outline-gray-2 text-xs" /></label>
          <label class="flex items-center gap-1">Through <input v-model="end" type="date" class="rounded-8 border-outline-gray-2 text-xs" /></label>
          <Button v-if="start || end" size="sm" variant="ghost" @click="start = ''; end = ''">Clear dates</Button>
        </div>
      </details>
    </div>
    <div>
      <p v-if="error" role="alert" class="text-sm text-red-800">{{ error }}</p>
      <p v-else-if="!rows.length" class="lead-section-empty">{{ busy ? 'Loading activity…' : 'No activity matches these filters.' }}</p>
      <ol v-if="rows.length" class="lead-timeline" aria-label="Activity events">
        <li v-for="row in rows.slice(0, visibleLimit)" :key="row.activity_key">
          <span class="lead-timeline-marker"><Icon :name="`lucide-${kinds[row.kind][0]}`" class="size-3.5" /></span>
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5">
              <p class="flex flex-wrap items-baseline gap-x-2"><strong class="text-sm">{{ row.kind }}</strong><span class="text-xs text-ink-gray-6">{{ row.actor }}</span></p>
              <time class="text-xs text-ink-gray-6" :title="date(row.timestamp, true)">{{ relative(row.timestamp) }} · {{ date(row.timestamp, true) }}</time>
            </div>
            <p v-if="row.content" class="mt-1 whitespace-pre-wrap break-words text-sm">{{ ['Note', 'Task', 'Call'].includes(row.kind) ? plain(row.content) : row.content }}</p>
            <div class="mt-1 flex flex-wrap items-center gap-1">
              <Badge v-if="row.outcome" :label="row.outcome" />
              <RouterLink v-if="row.kind === 'Campaign'" :to="row.document ? { name: 'campaign', params: { id: row.document } } : { name: 'campaigns' }" class="text-xs text-teal-800 underline">{{ linkLabel(row) }}</RouterLink>
              <Button v-else size="sm" variant="ghost" @click="follow(row)">{{ linkLabel(row) }}</Button>
            </div>
          </div>
        </li>
      </ol>
      <Button v-if="cursor || visibleLimit < rows.length" class="mt-2" size="sm" variant="ghost" :loading="busy" @click="showMore">Show older activity</Button>
    </div>
  </section>
</template>
