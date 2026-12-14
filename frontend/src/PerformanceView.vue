<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { Alert, Avatar, Badge, Button, FormControl, Icon, Select, Spinner, TabButtons } from 'frappe-ui'
import PerformanceReviews from './PerformanceReviews.vue'
import PerformanceTrend from './PerformanceTrend.vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { call, callDuration, date, tone } from './api'

const props = defineProps({ manager: Boolean, stages: Array, revision: Number })
const emit = defineEmits(['notice'])
const report = ref(null)
const reviewData = ref(null)
const start = ref('')
const end = ref('')
const activeTab = ref('overview')
const sortBy = ref('name')
const kind = ref('')
const busy = ref(false)
const error = ref('')
const dialog = ref(null)
let request = 0

const person = computed(() => report.value?.person)
const activity = computed(() => person.value?.activity)
const portfolio = computed(() => person.value?.portfolio)
const percent = (value, max) => max ? `${Math.round(value / max * 100)}%` : '—'
const number = value => Number(value || 0).toLocaleString('en-IN')
const timeToOutreach = value => {
  if (value == null) return '—'
  if (value < 60) return `${number(value)} min`
  const hours = Math.floor(value / 60)
  return hours < 24 ? `${number(hours)} h ${value % 60} min` : `${number(Math.floor(hours / 24))} d ${hours % 24} h`
}
const tabs = [{ label: 'Overview', value: 'overview' }, { label: 'Recent activity', value: 'activity' }, { label: 'Reviews', value: 'reviews' }]
const sorts = [
  { value: 'name', label: 'Name' },
  { value: 'active', label: 'Active leads' },
  { value: 'overdue', label: 'Overdue follow-ups' },
  { value: 'reached', label: 'Leads reached' },
  { value: 'flags', label: 'Open flags' },
]
const labels = { Voice: 'Outbound call', SMS: 'SMS', WhatsApp: 'WhatsApp' }
const team = computed(() => [...(report.value?.team || [])].sort((a, b) => {
  const values = row => ({
    name: 0, active: row.portfolio.active, overdue: row.portfolio.overdue,
    reached: row.activity.leads_reached, flags: row.open_flags,
  })
  return Number(b.enabled) - Number(a.enabled) || values(b)[sortBy.value] - values(a)[sortBy.value]
    || a.full_name.localeCompare(b.full_name)
}))
const keyMetrics = computed(() => {
  if (!person.value) return []
  const a = activity.value
  const p = portfolio.value
  return [
    { title: 'Active caseload', value: number(p.active), foot: `${number(p.assigned)} assigned · ${number(p.high_priority)} high priority`, icon: 'lucide-users' },
    { title: 'Leads reached', value: number(a.leads_reached), foot: `${number(a.leads_worked)} unique enquiries worked`, icon: 'lucide-messages-square' },
    { title: 'Outbound answer rate', value: percent(a.connected, a.call_answers_known), foot: a.call_answers_known ? `${number(a.connected)} connected of ${number(a.call_answers_known)} with an answer result` : 'No completed, busy or unanswered calls', icon: 'lucide-phone' },
    { title: 'On-time follow-ups', value: percent(a.on_time, a.on_time + a.late), foot: `${number(a.on_time)} on time · ${number(a.completed)} completed`, icon: 'lucide-calendar-check' },
  ]
})
const pipeline = computed(() => {
  const counts = new Map((report.value?.pipeline || []).map(row => [row.label, Number(row.count)]))
  return [...new Set([...props.stages, ...counts.keys()])].map(label => ({ label, count: counts.get(label) || 0 }))
})
const breakdowns = computed(() => ([
  { title: 'Outbound calls', rows: report.value?.breakdown?.filter(row => row.kind === 'Voice') || [] },
  { title: 'Inbound calls', rows: report.value?.breakdown?.filter(row => row.kind === 'Inbound call') || [] },
  { title: 'Call outcomes logged', rows: report.value?.breakdown?.filter(row => row.kind === 'Call summary') || [] },
  { title: 'WhatsApp', rows: report.value?.breakdown?.filter(row => row.kind === 'WhatsApp') || [] },
  { title: 'SMS', rows: report.value?.breakdown?.filter(row => row.kind === 'SMS') || [] },
  { title: 'Stage transitions', rows: report.value?.breakdown?.filter(row => row.kind === 'Stage changed') || [] },
]))
const activityKinds = computed(() => [...new Set((report.value?.recent || []).map(row => row.kind))].sort())
const recent = computed(() => (report.value?.recent || []).filter(row => !kind.value || row.kind === kind.value))

async function load(args = {}) {
  const current = ++request
  busy.value = true
  error.value = ''
  try {
    const result = await call('performance.report', args)
    if (current !== request) return
    report.value = result
    start.value = result.start
    end.value = result.end
    reviewData.value = null
    if (result.person) {
      const reviews = await call('performance.reviews', { counsellor: result.person.name })
      if (current === request) reviewData.value = reviews
    }
  } catch (err) {
    if (current === request) error.value = err.message
  } finally {
    if (current === request) busy.value = false
  }
}

function currentArgs(user = person.value?.name) {
  return {
    ...(report.value ? { start: report.value.start, end: report.value.end } : {}),
    ...(user ? { counsellor: user } : {}),
  }
}

function selectPerson(user) {
  if (busy.value || user === person.value?.name) return
  activeTab.value = 'overview'
  kind.value = ''
  load(currentArgs(user))
}

function writeReview(type = 'Feedback') {
  if (!person.value || !reviewData.value) return
  const subject = person.value
  const args = currentArgs(subject.name)
  dialog.value = {
    title: type === 'Flag' ? `Flag ${subject.full_name} for review` : `Review ${subject.full_name}`,
    message: `Review period ${date(args.start)} – ${date(args.end)}. Choose who can read this review.`,
    fields: [
      { key: 'kind', label: 'Type', type: 'select', options: reviewData.value.kinds, value: type, required: true },
      { key: 'category', label: 'Category', type: 'select', options: reviewData.value.categories, required: true },
      { key: 'title', label: 'Title', maxlength: 120, required: true },
      { key: 'feedback', label: 'Feedback and next steps', type: 'textarea', maxlength: 2000, required: true },
      { key: 'visibility', label: 'Visibility', type: 'select', value: 'Managers only', options: [
        { value: 'Managers only', label: 'Managers only' }, { value: 'Shared', label: 'Share with this counsellor' },
      ], required: true },
    ],
    action: 'Save review',
    submit: async values => {
      await call('performance.save_review', { ...args, ...values }, true)
      activeTab.value = 'reviews'
      emit('notice', values.kind === 'Flag' ? 'Performance flag opened' : 'Review saved')
      await load(args)
    },
  }
}

function resolveFlag(row) {
  const args = currentArgs()
  dialog.value = {
    title: 'Resolve flag', message: row.title, action: 'Resolve flag',
    fields: [{ key: 'resolution', label: 'Resolution notes', type: 'textarea', maxlength: 1000 }],
    submit: async values => {
      await call('performance.resolve_flag', { name: row.name, ...values }, true)
      emit('notice', 'Performance flag resolved')
      await load(args)
    },
  }
}

watch(() => props.revision, () => load(currentArgs()))
onMounted(() => load())
</script>

<template>
  <div class="mx-auto grid max-w-screen-xl gap-5">
    <header class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold">{{ manager ? 'Team performance' : 'My performance' }}</h1>
        <p class="mt-1.5 text-ink-gray-6">Caseload today and activity in the selected period.</p>
      </div>
      <form v-if="report" class="flex flex-wrap items-end gap-2" aria-label="Reporting period"
        @submit.prevent="kind = ''; load({ ...currentArgs(), start, end })">
        <div class="w-36"><FormControl v-model="start" type="date" label="From" required /></div>
        <div class="w-36"><FormControl v-model="end" type="date" label="To" required /></div>
        <Button variant="outline" type="submit" icon-left="lucide-calendar-days" :loading="busy">Apply dates</Button>
      </form>
    </header>
    <Alert v-if="error" :title="error" theme="red" />
    <div v-if="busy && !report" class="grid place-items-center py-20"><Spinner class="size-5" /></div>
    <div v-else-if="report && !person" class="performance-panel text-ink-gray-6">Add an admissions counsellor to see team performance.</div>
    <template v-if="person">
      <section v-if="manager" class="overflow-hidden rounded-8 border border-outline-gray-2" aria-labelledby="performance-team-title">
        <header class="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
          <h2 id="performance-team-title" class="text-lg font-semibold">Counsellors</h2>
          <Select v-model="sortBy" aria-label="Sort counsellors" :options="sorts" />
        </header>
        <div class="workspace-table">
          <table>
            <thead><tr><th>Counsellor</th><th>Active leads</th><th>Leads reached</th><th>Calls connected</th><th>Follow-ups overdue</th><th>Open flags</th></tr></thead>
            <tbody>
              <tr v-for="member in team" :key="member.name" :class="{ 'performance-selected': member.name === person.name }">
                <td>
                  <Button variant="ghost" type="button" class="workspace-content-button !h-auto !justify-start gap-2 rounded-8 text-left" :aria-pressed="person.name === member.name" :disabled="busy" @click="selectPerson(member.name)">
                    <Avatar :label="member.full_name" size="sm" />
                    <span><span class="block font-semibold">{{ member.full_name }}</span><span v-if="member.designation" class="block text-sm text-ink-gray-6">{{ member.designation }}</span></span>
                    <Badge v-if="!Number(member.enabled)" label="Inactive" />
                  </Button>
                </td>
                <td>{{ number(member.portfolio.active) }}</td><td>{{ number(member.activity.leads_reached) }}</td><td>{{ number(member.activity.connected) }}</td>
                <td><Badge v-if="member.portfolio.overdue" :label="number(member.portfolio.overdue)" theme="amber" /><span v-else>0</span></td>
                <td><Badge v-if="member.open_flags" :label="number(member.open_flags)" theme="amber" /><span v-else>0</span></td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <div class="flex flex-wrap items-center justify-between gap-3 border-b border-outline-gray-2 pb-3">
        <div class="flex items-center gap-3">
          <Avatar :label="person.full_name" size="lg" />
          <div><h2 class="text-xl font-semibold">{{ person.full_name }}</h2><p v-if="person.designation" class="mt-1 text-sm text-ink-gray-6">{{ person.designation }}</p></div>
        </div>
        <div v-if="manager" class="flex flex-wrap gap-2">
          <Button variant="outline" icon-left="lucide-flag" :disabled="busy || !reviewData" @click="writeReview('Flag')">Flag for review</Button>
          <Button variant="solid" icon-left="lucide-clipboard-pen-line" :disabled="busy || !reviewData" @click="writeReview()">Write review</Button>
        </div>
      </div>
      <div class="flex items-center justify-between gap-2">
        <TabButtons v-model="activeTab" :options="tabs" />
        <Spinner v-if="busy" class="size-4" />
      </div>

      <template v-if="activeTab === 'overview'">
        <div class="performance-metrics" aria-label="Performance highlights">
          <div v-for="metric in keyMetrics" :key="metric.title" class="min-w-0 px-4 py-3">
            <div class="flex items-center justify-between gap-2 text-sm text-ink-gray-6">{{ metric.title }}<Icon :name="metric.icon" class="size-4 shrink-0" /></div>
            <div class="mt-2 text-2xl font-semibold tabular-nums">{{ metric.value }}</div>
            <div class="mt-1.5 text-sm text-ink-gray-6">{{ metric.foot }}</div>
          </div>
        </div>
        <div class="grid gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <PerformanceTrend :rows="report.trend" :start="report.start" :end="report.end" />
          <section class="performance-panel" aria-labelledby="performance-pipeline-title">
            <h3 id="performance-pipeline-title" class="text-lg font-semibold">Assigned pipeline</h3>
            <div class="mt-3 grid gap-2.5">
              <div v-for="row in pipeline" :key="row.label">
                <div class="mb-1 flex justify-between gap-2 text-sm"><span>{{ row.label }}</span><span class="font-medium tabular-nums">{{ number(row.count) }}</span></div>
                <div class="performance-pipeline-track"><span :style="{ width: percent(row.count, portfolio.assigned || 1) }" /></div>
              </div>
            </div>
          </section>
        </div>
        <div class="grid gap-4 md:grid-cols-3">
          <section class="performance-panel">
            <h3 class="text-lg font-semibold">Lead management</h3>
            <dl class="performance-list">
              <div><dt>Created</dt><dd>{{ number(activity.leads_created) }}</dd></div>
              <div><dt>Received by reassignment</dt><dd>{{ number(activity.leads_received) }}</dd></div>
              <div><dt>Average time to first outreach</dt><dd :title="`Across ${number(activity.responses)} handoffs with an outreach attempt`">{{ timeToOutreach(activity.first_outreach_minutes) }}</dd></div>
              <div><dt>New leads in current caseload</dt><dd>{{ number(portfolio.new_leads) }}</dd></div>
              <div><dt>Leads moved to application</dt><dd>{{ number(activity.applications) }}</dd></div>
              <div><dt>Leads moved to admitted</dt><dd>{{ number(activity.admissions) }}</dd></div>
              <div><dt>Notes written</dt><dd>{{ number(activity.notes) }}</dd></div>
            </dl>
          </section>
          <section class="performance-panel">
            <h3 class="text-lg font-semibold">Follow-ups</h3>
            <dl class="performance-list">
              <div><dt>Scheduled</dt><dd>{{ number(activity.scheduled) }}</dd></div>
              <div><dt>Completed late</dt><dd>{{ number(activity.late) }}</dd></div>
              <div><dt>Open now</dt><dd>{{ number(portfolio.open_followups) }}</dd></div>
              <div><dt>Due later today</dt><dd>{{ number(portfolio.due_today) }}</dd></div>
              <div><dt>Overdue</dt><dd>{{ number(portfolio.overdue) }}</dd></div>
              <div><dt>Open without a due time</dt><dd>{{ number(portfolio.unscheduled) }}</dd></div>
            </dl>
          </section>
          <section class="performance-panel">
            <h3 class="text-lg font-semibold">Communication</h3>
            <dl class="performance-list">
              <div><dt>Outbound calls requested</dt><dd>{{ number(activity.calls) }}</dd></div>
              <div><dt>Inbound calls answered</dt><dd>{{ number(activity.inbound_answered) }} / {{ number(activity.inbound) }}</dd></div>
              <div><dt>Average measured call duration</dt><dd>{{ callDuration(activity.average_seconds) }}</dd></div>
              <div><dt>Call summaries saved</dt><dd>{{ number(activity.call_summaries) }}</dd></div>
              <div><dt>Messages delivered or read</dt><dd>{{ number(activity.delivered) }} / {{ number(activity.messages) }}</dd></div>
              <div><dt>Campaign requests</dt><dd>{{ number(activity.campaign_messages) }}</dd></div>
            </dl>
          </section>
        </div>
        <section class="performance-panel">
          <h3 class="text-lg font-semibold">Activity breakdown</h3>
          <div class="mt-4 grid gap-x-6 gap-y-5 sm:grid-cols-2 lg:grid-cols-3">
            <div v-for="group in breakdowns" :key="group.title">
              <h4 class="font-semibold">{{ group.title }}</h4>
              <dl v-if="group.rows.length" class="performance-list">
                <div v-for="row in group.rows" :key="`${row.state}-${row.campaign}`">
                  <dt>{{ row.state || 'Unspecified' }}<span v-if="Number(row.campaign)" class="text-ink-gray-6"> · Campaign</span></dt>
                  <dd>{{ number(row.count) }}</dd>
                </div>
              </dl>
              <p v-else class="mt-2 text-sm text-ink-gray-6">No activity in this period.</p>
            </div>
          </div>
        </section>
        <div class="grid gap-4 md:grid-cols-2">
          <section v-for="[title, rows] in [['Assigned by programme', report.programmes], ['Assigned by source', report.sources]]" :key="title" class="performance-panel">
            <h3 class="text-lg font-semibold">{{ title }}</h3>
            <dl v-if="rows.length" class="performance-list max-h-64 overflow-y-auto">
              <div v-for="row in rows" :key="row.label"><dt>{{ row.label }}</dt><dd>{{ number(row.count) }}</dd></div>
            </dl>
            <p v-else class="mt-2 text-sm text-ink-gray-6">No assigned leads.</p>
          </section>
        </div>
        <p class="text-sm text-ink-gray-6">Simulated calls and messages appear in these totals. Leads reached counts completed calls or delivered messages. Stage changes, handoffs and on-time follow-up measures use activity recorded after tracking was enabled.</p>
      </template>

      <section v-else-if="activeTab === 'activity'" class="performance-panel">
        <header class="flex flex-wrap items-center justify-between gap-2">
          <h3 class="text-lg font-semibold">Latest recorded work</h3>
          <Select v-if="activityKinds.length" v-model="kind" aria-label="Filter recent activity" :options="[{ label: 'All activity', value: '' }, ...activityKinds.map(value => ({ label: labels[value] || value, value }))]" />
        </header>
        <p v-if="!recent.length" class="mt-4 text-ink-gray-6">No recent activity matches this view.</p>
        <div v-else class="mt-3 divide-y divide-outline-gray-2">
          <article v-for="(row, index) in recent" :key="index" class="flex flex-wrap items-center justify-between gap-2 py-3">
            <div><h4 class="font-medium">{{ labels[row.kind] || row.kind }}</h4><a v-if="row.lead" class="mt-1 inline-block text-sm text-ink-gray-6 hover:underline" :href="`#/lead/${row.lead}`">{{ row.lead_name }}</a></div>
            <div class="flex flex-wrap items-center gap-2"><Badge v-if="row.state" :label="row.state" :theme="tone(row.state)" /><span class="text-sm text-ink-gray-6">{{ date(row.occurred, true) }}</span></div>
          </article>
        </div>
      </section>
      <PerformanceReviews v-else-if="reviewData" :key="person.name" :items="reviewData.items" :manager="manager" @resolve="resolveFlag" />
    </template>
    <WorkspaceDialog :dialog="dialog" @close="dialog = null" @saved="dialog = null" />
  </div>
</template>
