<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { Alert, Badge, Button, Dialog, Icon, Spinner, TextInput } from 'frappe-ui'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { call, date, plain } from './api'

const props = defineProps({
  recentLeads: { type: Array, default: () => [] },
  taskId: String,
  leadId: String,
  tasksOnly: Boolean,
  revision: Number,
})
const emit = defineEmits(['open-lead', 'open-performance', 'updated'])
const data = ref(null)
const loading = ref(false)
const error = ref('')
const notice = ref('')
const dialog = ref(null)
const selected = ref('today')
const offset = ref(0)
const picking = ref(false)
const applicantSearch = ref('')
const applicants = ref([])
const finding = ref(false)
const findError = ref('')
let loadRequest = 0
let findRequest = 0
let searchTimer

const groups = [
  ['today', 'Today’s follow-ups', 'lucide-calendar-clock'],
  ['overdue', 'Overdue tasks', 'lucide-alarm-clock'],
  ['whatsapp', 'Unread WhatsApp', 'lucide-message-circle'],
  ['callbacks', 'Pending callbacks', 'lucide-phone-forwarded'],
  ['assigned', 'Newly assigned leads', 'lucide-user-plus'],
  ['missed', 'Missed calls', 'lucide-phone-missed'],
  ['priority', 'High-priority enquiries', 'lucide-flag'],
  ['appointments', 'Upcoming appointments', 'lucide-calendar-days'],
  ['recent', 'Recently viewed leads', 'lucide-history'],
]
const metrics = [
  ['leads_reached', 'Leads reached'], ['calls', 'Calls placed'], ['messages', 'Messages sent'],
  ['completed', 'Tasks completed'], ['on_time', 'Completed on time'],
]
const kinds = ['Follow-up', 'Callback', 'Appointment', 'Application deadline', 'Missing documents']
const priorities = ['High', 'Medium', 'Low']
const recent = computed(() => props.recentLeads.map(row => ({
  lead: row.name, lead_name: row.lead_name, programme: row.uc_programme, panel: 'activity',
})))
const section = computed(() => {
  if (props.tasksOnly) return data.value?.groups.tasks
  if (selected.value === 'recent') return { items: recent.value, count: recent.value.length }
  return data.value?.groups[selected.value]
})
const sectionLabel = computed(() => props.tasksOnly ? 'Open tasks' : groups.find(([key]) => key === selected.value)?.[1])

async function load() {
  const request = ++loadRequest
  loading.value = true
  error.value = ''
  try {
    const next = props.taskId ? await call('productivity.task', { name: props.taskId })
      : props.leadId ? await call('productivity.lead_tasks', { lead: props.leadId })
        : await call('productivity.dashboard', { task_offset: props.tasksOnly ? offset.value : 0 })
    if (request === loadRequest) {
      data.value = next
      if (props.tasksOnly && next.groups) offset.value = next.groups.tasks.offset
    }
  } catch (err) {
    if (request === loadRequest) {
      data.value = null
      error.value = err.message
    }
  } finally {
    if (request === loadRequest) loading.value = false
  }
}

watch(() => [props.taskId, props.leadId, props.tasksOnly], () => {
  data.value = null
  offset.value = 0
  notice.value = ''
  load()
}, { immediate: true })
watch(() => props.revision, load)
onUnmounted(() => {
  loadRequest++
  findRequest++
  clearTimeout(searchTimer)
})

async function searchApplicants() {
  const request = ++findRequest
  finding.value = true
  findError.value = ''
  try {
    const result = await call('list_leads', { search: applicantSearch.value })
    if (request === findRequest) applicants.value = result.items
  } catch (err) {
    if (request === findRequest) findError.value = err.message
  } finally {
    if (request === findRequest) finding.value = false
  }
}

watch(applicantSearch, () => {
  clearTimeout(searchTimer)
  if (picking.value) searchTimer = setTimeout(searchApplicants, 180)
})

function saved(message) {
  dialog.value = null
  notice.value = message
  emit('updated')
  load()
}

function openLead(row, panel = row.panel || 'activity') {
  emit('open-lead', { lead: row.lead, panel })
}

function create(row) {
  picking.value = false
  const requestKey = crypto.randomUUID()
  dialog.value = {
    title: 'Create follow-up', message: row.lead_name, action: 'Create follow-up',
    fields: [
      { key: 'kind', label: 'Task type', type: 'select', options: kinds, value: row.panel === 'calling' ? 'Callback' : kinds[0], required: true },
      { key: 'due', label: 'Due date and time (IST)', type: 'datetime', required: true },
      { key: 'priority', label: 'Priority', type: 'select', options: priorities, value: 'Medium', required: true },
      { key: 'notes', label: 'Notes', type: 'textarea' },
    ],
    submit: async values => {
      await call('productivity.create_task', { ...values, lead: row.lead, request_key: requestKey }, true)
      saved('Follow-up created.')
    },
  }
}

function chooseApplicant() {
  if (props.leadId && data.value) {
    create({ lead: props.leadId, lead_name: data.value.lead_name })
    return
  }
  picking.value = true
  applicantSearch.value = ''
  applicants.value = []
  searchApplicants()
}

function reschedule(row) {
  dialog.value = {
    title: 'Reschedule task', message: row.lead_name, action: 'Save schedule',
    fields: [
      { key: 'due', label: 'Due date and time (IST)', type: 'datetime', value: row.due?.replace('T', ' ').slice(0, 19), required: true },
      { key: 'priority', label: 'Priority', type: 'select', options: priorities, value: row.priority || 'Medium', required: true },
      { key: 'notes', label: 'Notes', type: 'textarea', value: plain(row.notes) },
    ],
    submit: async values => {
      await call('productivity.reschedule_task', { ...values, name: row.task }, true)
      saved('Task rescheduled.')
    },
  }
}

function complete(row) {
  dialog.value = {
    title: 'Complete task', message: row.lead_name, action: 'Complete task',
    fields: [{ key: 'outcome', label: 'Completion outcome', type: 'textarea', required: true, maxlength: 500 }],
    submit: async values => {
      await call('productivity.finish_task', { ...values, name: row.task }, true)
      saved('Task completed.')
    },
  }
}

function groupCount(key) {
  return key === 'recent' ? recent.value.length : (data.value?.groups[key]?.count || 0)
}

function channelLabel(panel) {
  return panel === 'whatsapp' ? 'Open WhatsApp' : panel === 'calling' ? 'Open Calling' : 'Open lead'
}

function taskPage(next) {
  offset.value = next
  load()
}
</script>

<template>
  <section class="counsellor-work" :class="leadId ? 'counsellor-work--embedded' : 'mx-auto w-full max-w-screen-xl'">
    <header v-if="!leadId" class="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 class="text-2xl font-semibold">{{ taskId ? 'Task details' : tasksOnly ? 'Follow-ups' : 'Today' }}</h1>
        <p v-if="!taskId" class="mt-1.5 text-base text-ink-gray-6">
          {{ tasksOnly ? 'Manage your admissions tasks and callbacks. All times are in IST.' : 'See which applicants need your attention and plan your follow-ups.' }}
        </p>
      </div>
      <div class="flex flex-wrap gap-2">
        <Button variant="ghost" icon="lucide-refresh-cw" aria-label="Refresh counsellor workspace" :loading="loading" @click="load" />
        <Button v-if="!taskId" variant="solid" icon-left="lucide-plus" @click="chooseApplicant">Create follow-up</Button>
      </div>
    </header>
    <div v-else class="flex flex-wrap items-center justify-between gap-2">
      <h3 class="font-semibold">Follow-ups</h3>
      <Button variant="outline" size="sm" icon-left="lucide-plus" :disabled="!data" @click="chooseApplicant">Create follow-up</Button>
    </div>

    <Alert v-if="error" theme="red" :title="error" />
    <Alert v-if="notice" theme="green" :title="notice" />
    <Spinner v-if="loading && !data" class="size-5" aria-label="Loading counsellor workspace" />

    <template v-if="data && taskId">
      <article class="counsellor-section">
        <div class="flex flex-wrap items-center gap-2">
          <h2 class="text-lg font-semibold">{{ data.kind }}</h2>
          <Badge :theme="data.status === 'Closed' ? 'green' : 'gray'" :label="data.status" />
          <Badge :theme="data.priority === 'High' ? 'amber' : 'gray'" :label="data.priority || 'Medium'" />
        </div>
        <p class="text-base">{{ data.lead_name || data.lead }} · {{ date(data.due || data.date, !!data.due) }}</p>
        <p v-if="data.notes" class="whitespace-pre-wrap break-words text-base text-ink-gray-7">{{ plain(data.notes) }}</p>
        <p v-if="data.outcome" class="whitespace-pre-wrap text-base"><strong>Outcome</strong> {{ data.outcome }}</p>
        <div class="flex flex-wrap gap-2">
          <Button variant="outline" @click="openLead(data)">Open lead</Button>
          <Button v-if="data.kind === 'Callback'" variant="outline" icon-left="lucide-phone" @click="openLead(data, 'calling')">Open Calling</Button>
          <Button v-if="data.status === 'Open'" variant="outline" @click="reschedule(data)">Reschedule</Button>
          <Button v-if="data.status === 'Open'" variant="solid" @click="complete(data)">Complete task</Button>
        </div>
      </article>
    </template>

    <template v-else-if="data && leadId">
      <p v-if="!data.tasks.length" class="text-sm text-ink-gray-6">No open follow-ups for this applicant.</p>
      <ul v-else class="counsellor-list">
        <li v-for="row in data.tasks" :key="row.task" class="counsellor-row">
          <div class="min-w-0">
            <RouterLink class="counsellor-link !h-auto !whitespace-normal !px-0" :to="{ name: 'task', params: { id: row.task } }">{{ row.kind }}</RouterLink>
            <p class="text-sm text-ink-gray-6">{{ date(row.due || row.date, !!row.due) }} · {{ row.priority }}</p>
            <p v-if="row.notes" class="mt-1 whitespace-pre-wrap break-words text-sm">{{ plain(row.notes) }}</p>
          </div>
          <div class="counsellor-actions">
            <Button size="sm" variant="outline" @click="reschedule(row)">Reschedule</Button>
            <Button size="sm" variant="subtle" @click="complete(row)">Complete</Button>
          </div>
        </li>
      </ul>
    </template>

    <template v-else-if="data">
      <div v-if="!tasksOnly" class="counsellor-summary">
        <Button variant="ghost" v-for="[key, label, icon] in groups" :key="key" type="button" class="workspace-content-button counsellor-filter"
          :aria-pressed="selected === key" @click="selected = key">
          <Icon :name="icon" class="size-4 shrink-0" />
          <span class="min-w-0 break-words text-sm leading-tight">{{ label }}</span>
          <strong class="tabular-nums">{{ groupCount(key) }}</strong>
        </Button>
      </div>
      <div class="counsellor-columns" :class="{ 'counsellor-columns--single': tasksOnly }">
        <div v-if="!tasksOnly" class="counsellor-section">
          <header class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="text-lg font-semibold">Next action</h2>
            <Badge :label="`${data.queue_count} queued`" />
          </header>
          <p v-if="!data.queue.length" class="text-base text-ink-gray-6">You’re caught up. New replies and scheduled follow-ups will appear here.</p>
          <ol v-else class="counsellor-list">
            <li v-for="row in data.queue" :key="`${row.task || row.lead}:${row.rank}`" class="counsellor-row">
              <div class="min-w-0">
                <Button variant="ghost" type="button" class="counsellor-link !h-auto !whitespace-normal !px-0" @click="openLead(row)">{{ row.lead_name || row.lead }}</Button>
                <p class="text-sm font-medium text-ink-gray-7">{{ row.reason }}</p>
                <p class="text-sm text-ink-gray-6">{{ [row.programme, row.when && date(row.when, true)].filter(Boolean).join(' · ') }}</p>
              </div>
              <div class="counsellor-actions">
                <Button size="sm" variant="outline" @click="openLead(row)">{{ channelLabel(row.panel) }}</Button>
                <RouterLink v-if="row.task" class="counsellor-link text-sm" :to="{ name: 'task', params: { id: row.task } }">View task</RouterLink>
                <Button v-else-if="row.rank === 7" size="sm" variant="ghost" @click="create(row)">Schedule callback</Button>
              </div>
            </li>
          </ol>
          <p v-if="data.queue.length < data.queue_count" class="text-sm text-ink-gray-6">Showing the {{ data.queue.length }} highest-priority actions.</p>
        </div>
        <div v-if="section" class="counsellor-section">
          <header class="flex flex-wrap items-center justify-between gap-2">
            <h2 class="text-lg font-semibold">{{ sectionLabel }}</h2>
            <Badge :label="String(section.count)" />
          </header>
          <p v-if="!section.items.length" class="text-base text-ink-gray-6">Nothing to show here yet.</p>
          <ul v-else class="counsellor-list">
            <li v-for="row in section.items" :key="row.task || row.lead" class="counsellor-row">
              <div class="min-w-0">
                <Button variant="ghost" class="counsellor-link !h-auto !whitespace-normal !px-0" type="button" @click="openLead(row)">{{ row.lead_name || row.lead }}</Button>
                <p class="text-sm text-ink-gray-6">{{ [row.kind || row.programme, row.when && date(row.when, true)].filter(Boolean).join(' · ') }}</p>
                <p v-if="row.notes" class="mt-1 whitespace-pre-wrap break-words text-sm text-ink-gray-7">{{ plain(row.notes) }}</p>
              </div>
              <div class="counsellor-actions">
                <template v-if="row.task">
                  <RouterLink class="counsellor-link text-sm" :to="{ name: 'task', params: { id: row.task } }">View task</RouterLink>
                  <Button size="sm" variant="outline" @click="reschedule(row)">Reschedule</Button>
                  <Button size="sm" variant="subtle" @click="complete(row)">Complete</Button>
                </template>
                <template v-else>
                  <Button size="sm" variant="outline" @click="openLead(row)">{{ channelLabel(row.panel) }}</Button>
                  <Button v-if="selected === 'missed'" size="sm" variant="ghost" @click="create(row)">Schedule callback</Button>
                </template>
              </div>
            </li>
          </ul>
          <div v-if="tasksOnly && (offset || section.next != null)" class="flex items-center justify-between gap-2">
            <Button variant="outline" size="sm" :disabled="!offset || loading" @click="taskPage(Math.max(0, offset - data.page_size))">Previous</Button>
            <span class="text-sm text-ink-gray-6">{{ offset + 1 }}–{{ offset + section.items.length }} of {{ section.count }}</span>
            <Button variant="outline" size="sm" :disabled="section.next == null || loading" @click="taskPage(section.next)">Next</Button>
          </div>
          <p v-else-if="section.items.length < section.count" class="text-sm text-ink-gray-6">Showing the first {{ section.items.length }} of {{ section.count }}.</p>
        </div>
      </div>
      <div v-if="!tasksOnly" class="counsellor-section">
        <header class="flex flex-wrap items-center justify-between gap-2">
          <div><h2 class="text-lg font-semibold">Personal performance</h2><p class="text-sm text-ink-gray-6">Last seven calendar days</p></div>
          <Button variant="outline" @click="emit('open-performance')">View performance report</Button>
        </header>
        <dl class="counsellor-metrics">
          <div v-for="[key, label] in metrics" :key="key">
            <dt class="text-sm text-ink-gray-6">{{ label }}</dt><dd class="text-xl font-semibold">{{ data.performance[key] }}</dd>
          </div>
        </dl>
      </div>
    </template>

    <Dialog v-model:open="picking" title="Choose an applicant">
      <div class="flex flex-col gap-3">
        <TextInput v-model="applicantSearch" type="search" placeholder="Search by applicant, programme or phone" aria-label="Search applicants" />
        <Alert v-if="findError" theme="red" :title="findError" />
        <Spinner v-if="finding" class="size-5" aria-label="Searching applicants" />
        <p v-else-if="!applicants.length" class="text-sm text-ink-gray-6">No applicants found.</p>
        <ul v-else class="max-h-64 overflow-auto">
          <li v-for="row in applicants" :key="row.name">
            <Button variant="ghost" type="button" class="workspace-content-button !h-auto w-full flex-wrap items-center !justify-between gap-2 border-b border-outline-gray-2 px-2 py-3 text-left"
              @click="create({ lead: row.name, lead_name: row.lead_name })">
              <span class="font-medium">{{ row.lead_name || row.name }}</span>
              <span class="text-sm text-ink-gray-6">{{ row.uc_programme }}</span>
            </Button>
          </li>
        </ul>
      </div>
    </Dialog>
    <WorkspaceDialog :dialog="dialog" @close="dialog = null" />
  </section>
</template>

<style scoped>
.counsellor-work { display: grid; gap: 1.25rem; }
.counsellor-work--embedded { gap: .75rem; }
.counsellor-summary { @apply grid grid-cols-1 gap-2 min-[400px]:grid-cols-2 lg:grid-cols-3; }
.counsellor-filter { @apply !grid !h-auto min-h-10 min-w-0 grid-cols-[auto_minmax(0,1fr)_auto] !whitespace-normal gap-2 rounded-6 border border-outline-gray-2 px-3 py-2 text-left; }
.counsellor-filter[aria-pressed="true"] { @apply border-outline-blue-3 bg-surface-blue-2 text-ink-blue-5; }
.counsellor-columns { display: grid; gap: 1rem; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); align-items: start; }
.counsellor-columns--single { grid-template-columns: minmax(0, 1fr); }
.counsellor-section { display: grid; gap: .8rem; min-width: 0; padding: 1rem; border: 1px solid var(--outline-gray-2); border-radius: 8px; }
.counsellor-list > li { border-top: 1px solid var(--outline-gray-2); }
.counsellor-row { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .55rem .75rem; padding: .7rem 0; }
.counsellor-actions { display: flex; flex-wrap: wrap; align-items: center; gap: .35rem; }
.counsellor-link { text-align: left; font-weight: 600; overflow-wrap: anywhere; }
.counsellor-link:hover, .counsellor-link:focus-visible { text-decoration: underline; }
.counsellor-metrics { display: grid; grid-template-columns: repeat(auto-fit, minmax(8rem, 1fr)); gap: .7rem; }
.counsellor-metrics > div { border-top: 1px solid var(--outline-gray-2); padding-top: .65rem; }
@media (max-width: 950px) { .counsellor-columns { grid-template-columns: minmax(0, 1fr); } }
</style>
