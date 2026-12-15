<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Alert, Button, DatePicker, Select, Spinner } from 'frappe-ui'
import { call, callDuration } from './api'

const props = defineProps({ revision: Number })
const emit = defineEmits(['open-lead'])
const route = useRoute()
const router = useRouter()
const report = ref(null)
const selected = ref({})
const applied = ref({})
const detail = ref({ title: 'Enquiries', metric: 'total', value: '', offset: 0, items: [], busy: true })
const detailHeading = ref(null)
const busy = ref(false)
const error = ref('')
const showDefinitions = ref(false)
let dashboardRequest = 0
let drillRequest = 0

const fields = { programme: 'Programme', intake: 'Admission intake', counsellor: 'Counsellor', source: 'Enquiry source', campus: 'Campus', team: 'Team' }
const filterKeys = ['start', 'end', ...Object.keys(fields), 'stage', 'channel']
const admissions = [
  ['total', 'Total enquiries'], ['new', 'New enquiries'], ['assigned', 'Assigned leads'], ['unassigned', 'Unassigned leads'],
  ['contacted', 'Contacted applicants'], ['interested', 'Interested applicants'], ['started', 'Applications started'],
  ['submitted', 'Applications completed'], ['admitted', 'Confirmed admissions'], ['conversion', 'Conversion rate', '%'], ['lost', 'Lost leads'],
]
const operations = [
  ['followup_compliance', 'Follow-up compliance', '%'], ['overdue', 'Overdue follow-ups'], ['workload', 'Counsellor workload'],
  ['first_response', 'Average first response time', ' min'], ['average_duration', 'Average call duration', 'duration'],
  ['connected', 'Connected calls'], ['missed', 'Missed calls'], ['whatsapp_delivery', 'WhatsApp delivery rate', '%'],
  ['whatsapp_response', 'WhatsApp response rate', '%'], ['sms_delivery', 'SMS delivery rate', '%'],
]
const breakdowns = [
  ['programme', 'Programme-wise enquiries'], ['source', 'Enquiry sources'], ['stage', 'Stage distribution'], ['ageing', 'Overdue follow-up ageing'],
]
const resultLabels = Object.fromEntries([
  ...admissions, ...operations, ...breakdowns, ['channel', 'Channel activity'], ['enquiry_day', 'Daily enquiries'],
  ['communication_day', 'Daily communications'], ['counsellor_reached', 'Applicants reached'], ['followups_due', 'Due follow-ups'],
  ['campaign_eligible', 'Eligible recipients'], ['campaign_excluded', 'Excluded recipients'],
  ['campaign_attempts', 'Campaign attempts'], ['campaign_delivered', 'Delivered campaign messages'],
  ['campaign_failed', 'Failed campaign messages'], ['campaign_unresolved', 'Unresolved campaign messages'],
])
const ages = ['Under 24 hours', '1–2 days', '3–6 days', '7+ days']
const communicationSeries = [ ['calls', 'Calls'], ['whatsapp', 'WhatsApp'], ['sms', 'SMS'] ]
const filterEntries = computed(() => Object.entries(fields).filter(([key]) => !['campus', 'team'].includes(key) || report.value?.options[key]?.length))
const chips = computed(() => [
  ...Object.keys(fields).filter(key => applied.value[key]).map(key => ({
    key, label: `${fields[key]} · ${report.value?.options[key]?.find(item => item.name === applied.value[key])?.label || applied.value[key]}`,
  })),
  ...['stage', 'channel'].filter(key => applied.value[key]).map(key => ({ key, label: applied.value[key] })),
  ...(route.query.start || route.query.end ? [{ key: 'dates', label: `${siteDate(applied.value.start)} – ${siteDate(applied.value.end)}` }] : []),
])
const funnel = computed(() => admissions.filter(([key]) => ['total', 'contacted', 'interested', 'started', 'admitted'].includes(key)))
const trend = computed(() => report.value?.trend || [])
const teamMaximum = computed(() => Math.max(1, ...(report.value?.counsellors || []).map(row => Number(row.contacted))))
const breakdownRows = computed(() => Object.fromEntries(breakdowns.map(([key]) => {
  const rows = rowsFor(key)
  return [key, { rows, maximum: Math.max(1, ...rows.map(row => row.count)) }]
})))
const enquiryMaximum = computed(() => Math.max(1, ...trend.value.map(row => Number(row.enquiries))))
const activityMaximum = computed(() => Math.max(1, ...trend.value.flatMap(row => communicationSeries.map(([key]) => Number(row[key])))))
const number = value => Number(value || 0).toLocaleString('en-IN')
const dateOnly = new Intl.DateTimeFormat('en-IN', { timeZone: 'UTC', day: 'numeric', month: 'short' })
const dateTime = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'UTC', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
})

function display(value, unit = '') {
  if (value == null) return '—'
  if (unit === 'duration') return callDuration(value)
  return `${number(value)}${unit}`
}

function siteDate(value, withTime = false) {
  if (!value) return '—'
  const iso = value.length === 10 ? `${value}T00:00:00` : value.replace(' ', 'T').replace(/\.\d+$/, '')
  const timestamp = new Date(`${iso}Z`)
  if (Number.isNaN(timestamp.getTime())) return value
  return (withTime ? dateTime : dateOnly).format(timestamp)
}

function rowsFor(metric) {
  if (metric === 'ageing') return ages.map(label => report.value.ageing.find(row => row.label === label) || { label, count: 0 })
  return report.value.breakdowns.filter(row => row.dimension === metric)
}

function barSize(count, maximum) {
  return `${100 * count / Math.max(1, maximum)}%`
}

function operationNote(key) {
  const op = report.value.operations
  if (key === 'followup_compliance') return `${number(op.on_time_followups)} on time of ${number(op.due_followups)} due`
  if (key === 'whatsapp_response') return `${number(op.whatsapp_replies)} replied of ${number(op.whatsapp_delivered_leads)} reached`
  if (key === 'overdue' || key === 'workload') return 'Current snapshot'
  return ''
}

function routeFilters() {
  return Object.fromEntries(filterKeys.filter(key => typeof route.query[key] === 'string').map(key => [key, route.query[key]]))
}

function apply(filters = {}, metric, value) {
  const query = Object.fromEntries(filterKeys.filter(key => filters[key]).map(key => [key, filters[key]]))
  if (metric && metric !== 'total') query.metric = metric
  if (value) query.value = value
  return router.push({ name: 'analytics', query })
}

function removeFilter(key) {
  const filters = routeFilters()
  if (key === 'dates') { delete filters.start; delete filters.end }
  else delete filters[key]
  const { metric, value } = detail.value
  const clearsMetric = key === metric || (key === 'dates' && ['enquiry_day', 'communication_day'].includes(metric))
  apply(filters, clearsMetric ? 'total' : metric, clearsMetric ? '' : value)
}

async function load(filters = {}, { quiet = false } = {}) {
  if (quiet && busy.value) return
  const id = ++dashboardRequest
  const requested = { ...filters }
  if (!quiet) {
    drillRequest++
    busy.value = true
    error.value = ''
  }
  try {
    const result = await call('analytics.dashboard', requested)
    if (id !== dashboardRequest) return
    applied.value = { ...requested, start: result.start, end: result.end }
    if (!quiet) selected.value = { ...Object.fromEntries(Object.keys(fields).map(key => [key, ''])), ...applied.value }
    report.value = result
    const metric = Object.hasOwn(resultLabels, route.query.metric) ? route.query.metric : 'total'
    const filterValue = typeof route.query.value === 'string' ? route.query.value : ''
    await fetchResults(metric, filterValue, quiet ? detail.value.offset : 0)
  } catch (err) {
    if (id === dashboardRequest && !quiet) error.value = err.message
  } finally {
    if (id === dashboardRequest) busy.value = false
  }
}

async function fetchResults(metric, value = '', offset = 0) {
  const id = ++drillRequest
  const query = { ...applied.value, metric, value, offset }
  detail.value = { metric, title: resultLabels[metric], value, offset, busy: true }
  try {
    if (id !== drillRequest) return
    const result = await call('analytics.drilldown', query)
    if (id === drillRequest) detail.value = { ...detail.value, ...result, busy: false }
  } catch (err) {
    if (id === drillRequest) detail.value = { ...detail.value, error: err.message, busy: false }
  }
}

async function showList(metric, _title, value = '', filters = {}) {
  if (busy.value) return
  const next = { ...routeFilters(), ...filters }
  if (['programme', 'source', 'stage', 'channel'].includes(metric) && value) next[metric] = value
  if (['enquiry_day', 'communication_day'].includes(metric)) { next.start = value; next.end = value }
  await apply(next, metric, value)
  await nextTick()
  detailHeading.value?.focus({ preventScroll: true })
  detailHeading.value?.scrollIntoView({ block: 'nearest' })
}

function changePage(direction) {
  const { metric, value, offset } = detail.value
  fetchResults(metric, value, offset + direction * 30)
}

function showMember(member, metric, label) {
  showList(metric, `${member.label} · ${label}`, '', { counsellor: member.name })
}

watch(() => props.revision, () => load(routeFilters(), { quiet: true }))
watch(() => route.query, () => load(routeFilters()), { immediate: true })
</script>

<template>
  <div class="manager-dashboard mx-auto grid max-w-screen-2xl gap-5" :aria-busy="busy">
    <header class="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 class="text-2xl font-semibold">Manager dashboard</h1>
        <p class="mt-1.5 text-ink-gray-6">Track enquiry conversion, follow-ups and outreach across admissions.</p>
      </div>
      <span v-if="report" class="text-sm text-ink-gray-6">{{ report.timezone }}</span>
    </header>

    <div v-if="error" class="flex flex-wrap items-center gap-2">
      <Alert :title="error" theme="red" />
      <Button v-if="!report" variant="outline" @click="load()">Retry</Button>
    </div>
    <div v-if="busy && !report" class="grid place-items-center py-20" role="status" aria-label="Loading dashboard"><Spinner class="size-5" /></div>

    <template v-if="report">
      <form class="performance-panel dashboard-filters" aria-label="Dashboard filters" @submit.prevent="apply(selected, detail.metric, detail.value)">
        <DatePicker v-model="selected.start" label="From" required class="min-w-0" />
        <DatePicker v-model="selected.end" label="To" required class="min-w-0" />
        <Select v-for="[field, label] in filterEntries" :key="field" v-model="selected[field]" :label="label" class="min-w-0"
          :options="[{ value: '', label: 'All' }, ...report.options[field].map(option => ({ value: option.name || option, label: option.label || option }))]" />
        <Button variant="solid" type="submit" :loading="busy">Apply filters</Button>
        <Button variant="outline" :disabled="busy" @click="apply()">Reset</Button>
      </form>
      <div v-if="chips.length" class="flex flex-wrap items-center gap-2" aria-label="Applied filters">
        <Button v-for="chip in chips" :key="chip.key" size="sm" variant="outline" icon-right="lucide-x"
          :aria-label="`Remove filter ${chip.label}`" @click="removeFilter(chip.key)">{{ chip.label }}</Button>
      </div>

      <section class="performance-panel detail-panel" aria-labelledby="dashboard-list-title">
        <div class="panel-heading">
          <h2 id="dashboard-list-title" ref="detailHeading" tabindex="-1">{{ detail.title }}</h2>
          <Button v-if="detail.metric !== 'total'" variant="outline" @click="apply(routeFilters())">All matching enquiries</Button>
        </div>
        <p v-if="detail.busy" class="dashboard-empty" role="status">Loading records…</p>
        <Alert v-else-if="detail.error" :title="detail.error" theme="red" />
        <p v-else-if="!detail.items.length" class="dashboard-empty">No records match these filters.</p>
        <template v-else>
          <div class="workspace-table dashboard-results" tabindex="0" aria-label="Scrollable matching records">
            <table aria-labelledby="dashboard-list-title">
              <thead><tr><th>Enquiry</th><th>Programme</th><th>Status</th><th>Recorded</th></tr></thead>
              <tbody>
                <tr v-for="row in detail.items" :key="`${row.document}-${row.status}`">
                  <td><a :href="`#/lead/${row.lead}`" class="list-link" @click.prevent="emit('open-lead', row.lead)">{{ row.lead_name || row.lead }}</a></td>
                  <td>{{ row.programme || '—' }}</td><td>{{ row.status || '—' }}</td><td>{{ siteDate(row.occurred, true) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <div v-if="detail.offset || detail.has_more" class="mt-3 flex items-center gap-2">
            <Button variant="outline" :disabled="!detail.offset" @click="changePage(-1)">Previous</Button>
            <Button variant="outline" :disabled="!detail.has_more" @click="changePage(1)">Next</Button>
            <span class="text-sm text-ink-gray-6">Records {{ detail.offset + 1 }}–{{ detail.offset + detail.items.length }}</span>
          </div>
        </template>
      </section>

      <section aria-labelledby="dashboard-admissions">
        <div class="panel-heading">
          <h2 id="dashboard-admissions">Admissions</h2>
          <span class="text-sm text-ink-gray-6">{{ siteDate(report.start) }} – {{ siteDate(report.end) }}</span>
        </div>
        <div class="metric-grid metric-grid-admissions">
          <Button variant="ghost" v-for="[key, label, unit] in admissions" :key="key" type="button" class="workspace-content-button metric-card" @click="showList(key, label)">
            <span>{{ label }}</span><strong>{{ display(report.admissions[key], unit) }}</strong>
          </Button>
        </div>
      </section>

      <div class="chart-grid">
        <section class="performance-panel" aria-labelledby="dashboard-funnel">
          <div class="panel-heading"><h2 id="dashboard-funnel">Admissions conversion funnel</h2></div>
          <ul class="chart-list">
            <li v-for="[key, label] in funnel" :key="key">
              <Button variant="ghost" type="button" class="workspace-content-button chart-row" @click="showList(key, label)">
                <span>{{ label }}</span><strong>{{ number(report.admissions[key]) }}</strong>
                <span class="bar-track" aria-hidden="true"><span :style="{ width: barSize(report.admissions[key], report.admissions.total) }" /></span>
              </Button>
            </li>
          </ul>
        </section>
        <section class="performance-panel" aria-labelledby="dashboard-lead-trend">
          <div class="panel-heading"><h2 id="dashboard-lead-trend">Lead generation over time</h2></div>
          <div class="daily-scroll" tabindex="0" aria-label="Daily enquiry chart, scroll for more dates">
            <div class="daily-chart" :style="{ '--days': trend.length }">
              <Button variant="ghost" v-for="day in trend" :key="day.day" type="button" class="workspace-content-button day-button"
                :aria-label="`${siteDate(day.day)}, ${number(day.enquiries)} enquiries`" :title="`${siteDate(day.day)} · ${number(day.enquiries)} enquiries`"
                @click="showList('enquiry_day', `Enquiries on ${siteDate(day.day)}`, day.day)">
                <span class="day-plot" aria-hidden="true"><span class="day-bar enquiries" :style="{ height: barSize(day.enquiries, enquiryMaximum) }" /></span>
                <span class="day-label">{{ Number(day.day.slice(8)) }}</span>
              </Button>
            </div>
          </div>
        </section>
        <section v-for="[metric, label] in breakdowns" :key="metric" class="performance-panel" :aria-labelledby="`dashboard-${metric}`">
          <div class="panel-heading"><h2 :id="`dashboard-${metric}`">{{ label }}</h2></div>
          <p v-if="!breakdownRows[metric].rows.length" class="dashboard-empty">No enquiries match these filters.</p>
          <ul v-else class="chart-list breakdown-list">
            <li v-for="row in breakdownRows[metric].rows" :key="row.label">
              <Button variant="ghost" type="button" class="workspace-content-button chart-row" @click="showList(metric, `${label} · ${row.label || 'Unspecified'}`, row.label)">
                <span>{{ row.label || 'Unspecified' }}</span><strong>{{ number(row.count) }}</strong>
                <span class="bar-track" aria-hidden="true"><span :style="{ width: barSize(row.count, breakdownRows[metric].maximum) }" /></span>
              </Button>
            </li>
          </ul>
        </section>
      </div>

      <section aria-labelledby="dashboard-operations">
        <div class="panel-heading"><h2 id="dashboard-operations">Operations</h2></div>
        <div class="metric-grid">
          <Button variant="ghost" v-for="[key, label, unit] in operations" :key="key" type="button" class="workspace-content-button metric-card" @click="showList(key, label)">
            <span>{{ label }}</span><strong>{{ display(report.operations[key], unit) }}</strong>
            <small v-if="operationNote(key)">{{ operationNote(key) }}</small>
          </Button>
        </div>
      </section>

      <div class="chart-grid">
        <section class="performance-panel" aria-labelledby="dashboard-activity">
          <div class="panel-heading"><h2 id="dashboard-activity">Daily communication activity</h2></div>
          <div class="daily-scroll" tabindex="0" aria-label="Daily activity chart, scroll for more dates">
            <div class="daily-chart" :style="{ '--days': trend.length }">
              <Button variant="ghost" v-for="day in trend" :key="day.day" type="button" class="workspace-content-button day-button"
                :aria-label="`${siteDate(day.day)}, ${communicationSeries.map(([key, label]) => `${number(day[key])} ${label}`).join(', ')}`"
                :title="`${siteDate(day.day)} · ${communicationSeries.map(([key, label]) => `${number(day[key])} ${label}`).join(' · ')}`"
                @click="showList('communication_day', `Communication on ${siteDate(day.day)}`, day.day)">
                <span class="day-plot" aria-hidden="true">
                  <span v-for="[key] in communicationSeries" :key="key" class="day-bar" :class="key" :style="{ height: barSize(day[key], activityMaximum) }" />
                </span>
                <span class="day-label">{{ Number(day.day.slice(8)) }}</span>
              </Button>
            </div>
          </div>
          <div class="chart-legend"><span v-for="[key, label] in communicationSeries" :key="key"><i :class="key" />{{ label }}</span></div>
        </section>
        <section class="performance-panel" aria-labelledby="dashboard-channels">
          <div class="panel-heading"><h2 id="dashboard-channels">Channel effectiveness</h2></div>
          <div class="workspace-table">
            <table aria-labelledby="dashboard-channels">
              <thead><tr><th>Channel</th><th>Activity</th><th>Reached</th><th>Rate</th><th>Unresolved</th></tr></thead>
              <tbody><tr v-for="row in report.channels" :key="row.channel">
                <td><Button variant="ghost" class="list-link" type="button" @click="showList('channel', `${row.channel} activity`, row.channel)">{{ row.channel === 'Voice' ? 'Calls' : row.channel }}</Button></td>
                <td>{{ number(row.events) }}</td><td>{{ number(row.positive) }}</td><td>{{ display(row.rate, '%') }}</td><td>{{ number(row.unresolved) }}</td>
              </tr></tbody>
            </table>
          </div>
        </section>
      </div>

      <section class="performance-panel" aria-labelledby="dashboard-counsellors">
        <div class="panel-heading"><h2 id="dashboard-counsellors">Counsellor performance</h2></div>
        <p v-if="!report.counsellors.length" class="dashboard-empty">No counsellors match these filters.</p>
        <div v-else class="workspace-table">
          <table aria-labelledby="dashboard-counsellors">
            <thead><tr><th>Counsellor</th><th>Active workload</th><th>Applicants reached</th><th>Calls connected</th><th>Follow-ups overdue</th></tr></thead>
            <tbody><tr v-for="member in report.counsellors" :key="member.name">
              <td class="font-medium">{{ member.label }}</td>
              <td><Button variant="ghost" type="button" class="list-link" @click="showMember(member, 'workload', 'Active workload')">{{ number(member.workload) }}</Button></td>
              <td><Button variant="ghost" type="button" class="workspace-content-button chart-row member-chart" @click="showMember(member, 'counsellor_reached', 'Applicants reached')">
                <strong>{{ number(member.contacted) }}</strong>
                <span class="bar-track" aria-hidden="true"><span :style="{ width: barSize(member.contacted, teamMaximum) }" /></span>
              </Button></td>
              <td><Button variant="ghost" type="button" class="list-link" @click="showMember(member, 'connected', 'Calls connected')">{{ number(member.connected) }}</Button></td>
              <td><Button variant="ghost" type="button" class="list-link" @click="showMember(member, 'overdue', 'Follow-ups overdue')">{{ number(member.overdue) }}</Button></td>
            </tr></tbody>
          </table>
        </div>
      </section>

      <section class="performance-panel" aria-labelledby="dashboard-campaigns">
        <div class="panel-heading"><h2 id="dashboard-campaigns">Campaign performance</h2></div>
        <p v-if="!report.campaigns.length" class="dashboard-empty">No campaigns match these filters.</p>
        <div v-else class="workspace-table">
          <table aria-labelledby="dashboard-campaigns">
            <thead><tr><th>Campaign</th><th>State</th><th>Eligible</th><th>Excluded</th><th>Attempted</th><th>Delivered</th><th>Failed</th><th>Unresolved</th></tr></thead>
            <tbody><tr v-for="campaign in report.campaigns" :key="campaign.name">
              <td class="font-medium">{{ campaign.title }}</td><td>{{ campaign.state }}</td>
              <td v-for="[key, label] in [['eligible', 'Eligible'], ['excluded', 'Excluded'], ['attempts', 'Attempted'], ['delivered', 'Delivered'], ['failed', 'Failed'], ['unresolved', 'Unresolved']]" :key="key">
                <Button variant="ghost" type="button" class="list-link" @click="showList(`campaign_${key}`, `${campaign.title} · ${label}`, campaign.name)">{{ number(campaign[key === 'attempts' ? 'attempted' : key]) }}</Button>
              </td>
            </tr></tbody>
          </table>
        </div>
      </section>

      <section class="performance-panel dashboard-definitions">
        <Button variant="ghost" icon-left="lucide-info" :aria-expanded="showDefinitions" @click="showDefinitions = !showDefinitions">Metric definitions</Button>
        <dl v-if="showDefinitions">
          <dt>Admissions</dt><dd>Enquiries created during the selected dates, using stage and assignment at the end of the period. New and lost use that stage. The funnel counts each enquiry once per reached milestone, with later stages counting towards earlier milestones. Applications completed requires a recorded Application Submitted stage. Conversion divides admitted enquiries by total enquiries in the cohort.</dd>
          <dt>Workload and follow-ups</dt><dd>Workload is active enquiries currently assigned to counsellors. Overdue shows currently open tasks past their due time. Compliance divides on-time completions by elapsed due tasks in the period with a known outcome, including open ones. See <Button variant="ghost" type="button" class="list-link" @click="showList('followups_due', 'Due follow-ups')">all due follow-ups</Button>.</dd>
          <dt>First response</dt><dd>Time from an assignment in the period to that assignee’s first attempted one-to-one outreach before the next assignment or period end.</dd>
          <dt>Calls and messages</dt><dd>Activity uses the first attempt or inbound time, falling back to request time for older outbound records. Outcomes reflect the latest recorded state. Connected calls include calls in progress. Missed calls are busy or unanswered calls. Average duration uses completed calls with a recorded duration. Rates use definite outcomes only.</dd>
          <dt>WhatsApp responses</dt><dd>Share of unique recipients with a delivered message and a later inbound message during the selected dates.</dd>
          <dt>Campaigns and counsellors</dt><dd>Campaigns count recipient decisions and message attempts separately. Counsellor communication uses the recorded actor, including for enquiries later reassigned.</dd>
        </dl>
      </section>
    </template>
  </div>
</template>

<style scoped>
.dashboard-filters { display: flex; flex-wrap: wrap; align-items: end; gap: .65rem; }
.panel-heading { @apply mb-3 flex flex-wrap items-center justify-between gap-2; }
.panel-heading h2 { @apply text-lg font-semibold; }
.manager-dashboard { container-type: inline-size; }
.metric-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: .75rem; }
@container (min-width: 18rem) {
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@container (min-width: 34rem) {
  .metric-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}
@container (min-width: 56rem) {
  .metric-grid { grid-template-columns: repeat(5, minmax(0, 1fr)); }
  .metric-grid-admissions { grid-template-columns: repeat(6, minmax(0, 1fr)); }
}
.metric-card { @apply !flex !h-auto min-h-24 min-w-0 flex-col !items-start !justify-start !whitespace-normal gap-2 rounded-8 border border-outline-gray-2 bg-surface-base !p-3 text-left text-sm; }
.metric-card span:not(.truncate), .metric-card small {
  @apply text-ink-gray-6;
  white-space: normal;
  overflow-wrap: anywhere;
  max-width: 100%;
}
.metric-card strong { @apply text-xl font-semibold tabular-nums; }
.metric-card small { margin-top: auto; }
.metric-card:hover, .chart-row:hover, .day-button:hover { @apply border-outline-blue-3 bg-surface-blue-2; }
.chart-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr)); gap: 1rem; }
.chart-list { @apply grid gap-1; }
.breakdown-list { max-height: 18rem; overflow: auto; }
.chart-row { @apply !grid !h-auto w-full grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1 rounded-6 border border-transparent px-2 py-1.5 text-left text-sm; }
.member-chart { @apply max-w-40; }
.bar-track { @apply col-span-2 h-1.5 overflow-hidden rounded-full bg-surface-gray-2; }
.bar-track span { @apply block h-full rounded-full bg-surface-blue-6; }
.daily-scroll { overflow: auto; padding-block: .25rem; }
.daily-chart { display: grid; grid-template-columns: repeat(var(--days), minmax(1rem, 1fr)); gap: .15rem; }
.day-button { @apply !grid !h-auto gap-1 rounded-4 border border-transparent px-0.5; }
.day-plot { @apply flex h-24 items-end justify-center gap-px border-b border-outline-gray-2; }
.day-bar { width: 100%; max-width: .9rem; border-radius: 2px 2px 0 0; }
.enquiries, .calls { @apply bg-surface-blue-6; }
.whatsapp { @apply bg-surface-green-7; }
.sms { @apply bg-surface-orange-6; }
.day-label { @apply py-1 text-xs text-ink-gray-6; }
.chart-legend { @apply mt-2 flex flex-wrap gap-x-3 gap-y-1 text-sm text-ink-gray-6; }
.chart-legend span { @apply inline-flex items-center gap-1.5; }
.chart-legend i { @apply size-2 rounded-2; }
.dashboard-empty { @apply py-2 text-sm text-ink-gray-6; }
.detail-panel { @apply border-outline-blue-3; }
.dashboard-results { max-height: 15rem; }
.dashboard-results th { position: sticky; top: 0; z-index: 1; }
.list-link { @apply !h-auto !px-0 rounded-4 text-ink-blue-link underline underline-offset-2; text-decoration-color: var(--outline-blue-3); }
.dashboard-definitions dl { @apply mt-4 grid gap-y-1 text-sm; }
.dashboard-definitions dt { @apply font-medium; }
.dashboard-definitions dd { @apply mb-2 text-ink-gray-6; }
a:focus-visible, .daily-scroll:focus-visible { outline: 2px solid var(--outline-blue-4); outline-offset: 1px; }
</style>
