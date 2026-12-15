<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Badge, Button, DatePicker, Icon, Popover, Select, TextInput } from 'frappe-ui'
import { call, date, plain } from './api'
import { workspaceContext } from './leadWorkspace'

const { detail, action, openPanel } = inject(workspaceContext)
const route = useRoute()
const router = useRouter()
const focused = computed(() => typeof route.query.activity === 'string' ? route.query.activity : '')
const resultEntry = ref(null)
const kinds = {
  WhatsApp: ['lucide-message-circle', 'whatsapp'], SMS: ['lucide-message-square', 'sms'], Call: ['lucide-phone', 'calling'],
  Note: ['lucide-sticky-note', 'notes'], Task: ['lucide-calendar-check', 'tasks'], Assignment: ['lucide-user-round', 'applicant'],
  Consent: ['lucide-shield-check', 'applicant'], Stage: ['lucide-signpost', 'applicant'], Campaign: ['lucide-send', null],
  'Provider event': ['lucide-activity', null], Email: ['lucide-mail', null],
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
  focused.value, detail.value.lead.modified, detail.value.endpoints.map(row => [row.mapping_status, row.consent?.occurred_at]),
  ...detail.value.outbox.map(row => [row.name, row.state]), ...detail.value.incoming.map(row => row.name),
  ...detail.value.notes.map(row => row.name), ...detail.value.tasks.map(row => row.name),
  ...detail.value.calls.items.map(row => [row.id, row.state, row.outcome]),
]))
let request = 0
let timer

async function load(more = false, jump = false) {
  const current = ++request
  busy.value = true
  error.value = ''
  try {
    const result = await call('activity.timeline', { lead: detail.value.lead.name,
      ...(focused.value ? { focus: focused.value } : { kind: kind.value, actor: actor.value, start: start.value, end: end.value }),
      before: more ? cursor.value : '' })
    if (request !== current) return
    rows.value = more ? [...rows.value, ...result.items] : result.items
    cursor.value = result.before
    if (jump && result.items.length) {
      await nextTick()
      resultEntry.value?.querySelector('li')?.focus({ preventScroll: true })
      resultEntry.value?.scrollIntoView({ block: 'center' })
    }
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

watch(revision, () => load())
watch(focused, (value) => load(false, !!value), { immediate: true })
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

function clearFocused() {
  const { activity, ...query } = route.query
  router.replace({ name: 'lead', params: route.params, query })
}
</script>

<template>
  <section aria-label="Applicant activity timeline">
    <div v-if="focused" class="mb-2 flex items-center justify-between gap-2">
      <span class="text-sm text-ink-gray-6">Showing a match from global search</span>
      <Button size="sm" variant="ghost" @click="clearFocused">See all activity</Button>
    </div>
    <div v-else class="lead-activity-filters">
      <div class="flex min-w-0 flex-wrap gap-2">
        <Select v-model="kind" aria-label="Activity type" :options="[{ label: 'All activity', value: '' }, ...Object.keys(kinds)]" />
        <TextInput v-model="actor" class="min-w-24 flex-1" aria-label="Activity actor" placeholder="Filter by actor" />
      </div>
      <Popover align="start">
        <template #trigger>
          <Button size="sm" :variant="start || end ? 'subtle' : 'ghost'" icon-left="lucide-calendar-range"
            :aria-label="start || end ? 'Date range applied' : 'Date range'">Date range</Button>
        </template>
        <div class="grid gap-2 p-3">
          <DatePicker v-model="start" label="From" />
          <DatePicker v-model="end" label="Through" />
        </div>
      </Popover>
    </div>
    <div>
      <p v-if="error" role="alert" class="text-sm text-ink-red-7">{{ error }}</p>
      <p v-else-if="!rows.length" class="lead-section-empty">{{ busy ? 'Loading activity…' : 'No activity matches these filters.' }}</p>
      <ol v-if="rows.length" ref="resultEntry" class="lead-timeline" aria-label="Activity events">
        <li v-for="row in rows.slice(0, visibleLimit)" :key="row.activity_key" :tabindex="focused ? -1 : undefined">
          <span class="lead-timeline-marker"><Icon :name="kinds[row.kind][0]" class="size-3.5" /></span>
          <div class="min-w-0 flex-1">
            <div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-0.5">
              <p class="flex flex-wrap items-baseline gap-x-2"><strong class="text-sm">{{ row.kind }}</strong><span class="text-xs text-ink-gray-6">{{ row.actor }}</span></p>
              <time class="text-xs text-ink-gray-6" :title="date(row.timestamp, true)">{{ relative(row.timestamp) }} · {{ date(row.timestamp, true) }}</time>
            </div>
            <p v-if="row.content" class="mt-1 whitespace-pre-wrap break-words text-sm">{{ ['Note', 'Task', 'Call', 'Email'].includes(row.kind) ? plain(row.content) : row.content }}</p>
            <div class="mt-1 flex flex-wrap items-center gap-1">
              <Badge v-if="row.outcome" :label="row.outcome" />
              <RouterLink v-if="row.kind === 'Campaign'" :to="row.document ? { name: 'campaign', params: { id: row.document } } : { name: 'campaigns' }" class="text-xs text-ink-blue-link underline">{{ linkLabel(row) }}</RouterLink>
              <Button v-else size="sm" variant="ghost" @click="follow(row)">{{ linkLabel(row) }}</Button>
            </div>
          </div>
        </li>
      </ol>
      <Button v-if="cursor || visibleLimit < rows.length" class="mt-2" size="sm" variant="ghost" :loading="busy" @click="showMore">Show older activity</Button>
    </div>
  </section>
</template>
