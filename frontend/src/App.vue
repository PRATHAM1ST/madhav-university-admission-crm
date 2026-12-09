<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  Alert, Avatar, Badge, Button, Dialog, FrappeUIProvider, Icon, Select,
  Sidebar, SidebarItem, SidebarLabel, Spinner, TabButtons, TextInput,
} from 'frappe-ui'
import LeadDetail from './LeadDetail.vue'
import LeadTable from './LeadTable.vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import { call, date, tone } from './api'

const navigation = [
  ['leads', 'Leads', 'users'], ['conversations', 'Conversations', 'messages-square'],
  ['calls', 'Calls & recordings', 'phone'], ['followups', 'Follow-ups', 'calendar-clock'],
  ['campaigns', 'Campaigns', 'send', true], ['workflow', 'Workflow', 'workflow'],
  ['providers', 'Providers & costs', 'settings-2', true],
]
const boot = ref(null)
const page = ref('leads')
const leadId = ref('')
const busy = ref(false)
const sending = ref(false)
const error = ref('')
const feedback = ref(null)
const modal = ref(null)
const menu = ref(false)
const data = ref(null)
const search = ref('')
const stage = ref('')
const filter = ref('all')
const offset = ref(0)
const availableNav = computed(() => navigation.filter(item => !item[3] || boot.value?.is_manager))
const pageTitle = computed(() => page.value === 'lead' ? data.value?.lead?.lead_name || 'Enquiry' : navigation.find(x => x[0] === page.value)?.[1] || 'Leads')
const rows = computed(() => data.value?.items || [])
let request = 0
let searchTimer
let feedbackTimer
let pollTimer
let pendingSend

function notify(message, theme = 'green') {
  feedback.value = { message, theme }
  clearTimeout(feedbackTimer)
  feedbackTimer = setTimeout(() => feedback.value = null, 5500)
}

function go(destination) {
  menu.value = false
  if (location.hash === `#/${destination}`) return
  location.hash = `/${destination}`
}

function focusWorkspace() {
  document.getElementById('workspace-content')?.focus()
}

function route() {
  const [requestedPage, id] = location.hash.replace(/^#\/?/, '').split('/')
  page.value = requestedPage === 'lead' && id ? 'lead' : availableNav.value.some(x => x[0] === requestedPage) ? requestedPage : 'leads'
  leadId.value = page.value === 'lead' ? id : ''
  offset.value = 0
  data.value = null
  pendingSend = null
  clearTimeout(pollTimer)
  load()
}

async function load({ quiet = false } = {}) {
  const current = ++request
  if (!quiet) busy.value = true
  error.value = ''
  try {
    if (!boot.value) boot.value = await call('bootstrap')
    let result
    if (page.value === 'leads') {
      const [list, stats] = await Promise.all([
        call('list_leads', { search: search.value, stage: stage.value, priority: filter.value === 'priority' ? 'High' : '', followups: Number(filter.value === 'followups'), offset: offset.value }),
        call('overview'),
      ])
      result = { ...list, stats }
    } else if (page.value === 'lead') result = await call('lead_detail', { name: leadId.value })
    else if (page.value === 'conversations') result = await call('communication_log', { channel: 'Messages' })
    else if (page.value === 'calls') result = await call('communication_log', { channel: 'Voice' })
    else if (page.value === 'followups') result = await call('list_leads', { followups: 1, offset: offset.value })
    else if (page.value === 'campaigns') result = await call('campaigns.list_campaigns')
    else if (page.value === 'providers') result = await call('provider_health')
    if (current === request) data.value = result
  } catch (err) {
    if (current === request) error.value = err.message
  } finally {
    if (current === request) busy.value = false
  }
}

watch(search, () => {
  clearTimeout(searchTimer)
  offset.value = 0
  searchTimer = setTimeout(() => { if (page.value === 'leads') load({ quiet: true }) }, 280)
})
watch([stage, filter], () => { offset.value = 0; load({ quiet: true }) })

onMounted(async () => {
  busy.value = true
  try { boot.value = await call('bootstrap'); route() }
  catch (err) { error.value = err.message; busy.value = false }
  window.addEventListener('hashchange', route)
})
onUnmounted(() => {
  window.removeEventListener('hashchange', route)
  for (const timer of [searchTimer, feedbackTimer, pollTimer]) clearTimeout(timer)
})

function paginate(direction) {
  offset.value = Math.max(0, offset.value + direction * 50)
  load({ quiet: true })
}
function followReceipt(id, tries = 0) {
  clearTimeout(pollTimer)
  pollTimer = setTimeout(async () => {
    if (id !== leadId.value) return
    await load({ quiet: true })
    if (tries < 5 && data.value?.outbox?.some(item => ['Queued', 'Dispatching', 'Accepted'].includes(item.state))) followReceipt(id, tries + 1)
  }, 1500)
}
async function sendMessage(args, reset) {
  const lead = leadId.value
  const signature = JSON.stringify({ lead, ...args })
  if (pendingSend?.signature !== signature) pendingSend = { signature, key: crypto.randomUUID() }
  sending.value = true
  try {
    await call('send_message', { lead, ...args, idempotency_key: pendingSend.key }, true)
    pendingSend = null
    reset()
    notify('Message queued for simulation')
    await load({ quiet: true })
    followReceipt(lead)
  } catch (err) { notify(err.message, 'red') }
  finally { sending.value = false }
}

async function mutate(method, payload, message) {
  await call(method, payload, true)
  notify(message)
  await load({ quiet: true })
}

function openDialog(title, message, fields, action, submit) {
  modal.value = { title, message, fields, action, submit }
}
function newLead() {
  const source_key = crypto.randomUUID()
  openDialog('New lead', 'Save the enquiry first, then record contact consent on the lead.', [
    { key: 'first_name', label: 'First name', required: true, maxlength: 80 },
    { key: 'last_name', label: 'Last name', maxlength: 80 },
    { key: 'programme', label: 'Programme', required: true, maxlength: 120 },
    { key: 'cycle', label: 'Admission cycle', required: true, value: '2027–28', maxlength: 40 },
    { key: 'phone', label: 'Phone', type: 'tel', required: true, placeholder: '+91…' },
    { key: 'email', label: 'Email', type: 'email' },
    { key: 'city', label: 'City', maxlength: 80 },
    { key: 'source', label: 'Source', value: 'Manual enquiry', required: true, maxlength: 80 },
  ], 'Create lead', async values => {
    const result = await call('create_lead', { ...values, source_key }, true)
    notify('Enquiry saved')
    go(`lead/${result.name}`)
  })
}

async function leadAction(action, target) {
  const lead = leadId.value
  const event_key = crypto.randomUUID()
  try {
    if (action === 'note') openDialog('Save a counselling note', 'Set a follow-up time to create an assigned reminder.', [
      { key: 'content', label: 'Counselling note', type: 'textarea', required: true },
      { key: 'follow_up', label: 'Follow-up time (IST)', type: 'datetime-local' },
    ], 'Save note', values => mutate('add_note', { lead, content: values.content, follow_up: values.follow_up ? values.follow_up.replace('T', ' ') : null }, 'Note saved'))
    if (action === 'call') {
      const endpoint = data.value.endpoints.find(item => item.channel === 'Voice')
      if (!endpoint || endpoint.blocked_reason) throw new Error(endpoint?.blocked_reason || 'A verified voice endpoint is required.')
      openDialog('Simulate a counsellor call', 'The outcome is saved to CRM Call Log. No phone will ring and no recording is created.', [
        { key: 'scenario', label: 'Scenario', type: 'select', value: 'Success', options: [{ value: 'Success', label: 'Connected successfully' }, { value: 'Rejected', label: 'Rejected by provider' }, { value: 'Timeout', label: 'Timeout, outcome unknown' }] },
      ], 'Start simulation', async ({ scenario }) => {
        await mutate('send_message', { lead, channel: 'Voice', operation: 'Call', idempotency_key: event_key, scenario }, 'Call queued for simulation')
        followReceipt(lead)
      })
    }
    if (action === 'incoming') openDialog('Simulate a WhatsApp reply', 'A reply opens the service window. Enter STOP to record an opt-out.', [
      { key: 'content', label: 'Applicant message', type: 'textarea', required: true, value: 'Hi! Could you share the campus visit details?' },
    ], 'Save reply', values => mutate('simulate_incoming', { lead, ...values, event_key }, 'Incoming reply saved'))
    if (action === 'consent') {
      const revoke = target.has_consent
      openDialog(revoke ? `Revoke ${target.channel} consent` : `Record ${target.channel} consent`, revoke ? 'Queued requests for this channel will be suppressed.' : 'Record the permission evidence for admissions updates.', [
        { key: 'evidence', label: 'Evidence', type: 'textarea', required: true, maxlength: 1000 },
      ], 'Save consent evidence', values => mutate('record_consent', { lead, channel: target.channel, action: revoke ? 'Revoke' : 'Grant', ...values, event_key }, 'Consent evidence saved'))
    }
    if (action === 'receipt') openDialog('Resolve simulated timeout', 'This applies a dummy receipt to the original request.', [
      { key: 'status', label: 'Simulated result', type: 'select', value: 'Failed', options: [target.channel === 'Voice' ? 'Completed' : 'Delivered', 'Failed'] },
    ], 'Save receipt', values => mutate('simulate_receipt', { name: target.name, ...values, event_key }, 'Simulated receipt saved'))
    if (action === 'cancel') await mutate('cancel_intent', { name: target.name }, 'Queued request cancelled')
    if (action === 'complete') await mutate('complete_task', { name: target.name }, 'Follow-up completed')
    if (action === 'reassign') {
      const team = await call('team_members')
      openDialog('Reassign enquiry', 'Open follow-ups move with the enquiry.', [
        { key: 'assigned_to', label: 'Counsellor', type: 'select', value: data.value.lead.lead_owner, options: team.map(x => ({ label: x.full_name, value: x.name })), required: true },
      ], 'Reassign', values => mutate('update_lead', { name: lead, ...values }, 'Enquiry reassigned'))
    }
  } catch (err) { notify(err.message, 'red') }
}

async function simpleAction(method, args, message) {
  try { await mutate(method, args, message) } catch (err) { notify(err.message, 'red') }
}

async function newCampaign() {
  try {
    const result = await call('list_leads')
    openDialog('New campaign', 'Choose up to 50 recent enquiries. A different manager must approve the preview.', [
      { key: 'title', label: 'Campaign title', required: true },
      { key: 'template', label: 'Approved template', type: 'select', required: true, options: boot.value.templates.map(x => ({ label: `${x.title} · ${x.channel}`, value: x.name })) },
      { key: 'leads', label: 'Audience', type: 'checklist', required: true, options: result.items.map(x => ({ label: `${x.lead_name} · ${x.uc_programme}`, value: x.name })) },
    ], 'Save draft', values => mutate('campaigns.save_campaign', values, 'Campaign draft saved'))
  } catch (err) { notify(err.message, 'red') }
}

async function previewCampaign(row) {
  try {
    const preview = await call('campaigns.preview_campaign', { name: row.name }, true)
    const canApprove = row.created_by !== boot.value.user && !!preview.eligible_count
    await load({ quiet: true })
    modal.value = {
      title: 'Campaign preview', preview,
      message: `${preview.eligible_count} eligible · ${preview.excluded_count} excluded. ${canApprove ? 'Review this audience before approving.' : 'Approval requires eligible recipients and a manager other than the author.'}`,
      action: 'Approve audience',
      submit: canApprove ? () => mutate('campaigns.approve_campaign', { name: row.name, snapshot_hash: preview.snapshot_hash }, 'Campaign approved') : null,
    }
  } catch (err) { notify(err.message, 'red') }
}

async function signOut() {
  await fetch('/api/method/logout', { method: 'POST', headers: { 'X-Frappe-CSRF-Token': document.querySelector('meta[name="csrf-token"]').content } })
  location.href = '/login?redirect-to=/admissions'
}

const workflow = [
  ['users', 'Capture the enquiry', 'Create a native CRM Lead with an applicant, programme and admission cycle.'],
  ['shield-check', 'Record consent', 'Check each channel before contacting an applicant. An opt-out blocks queued messages.'],
  ['messages-square', 'Have the conversation', 'Use approved templates or reply during an open WhatsApp window. Simulated calls appear in CRM Call Log.'],
  ['calendar-clock', 'Plan the follow-up', 'Save counselling notes, set the next due time and mark reminders complete.'],
  ['circle-alert', 'Review uncertain outcomes', 'A simulated timeout stays open for reconciliation. A receipt updates the original request.'],
]
</script>

<template>
  <FrappeUIProvider>
    <a href="#workspace-content" class="sr-only focus:not-sr-only" @click.prevent="focusWorkspace">Skip to workspace</a>
    <div v-if="!boot" class="grid min-h-screen place-items-center p-6">
      <Alert v-if="error" :title="error" theme="red" /><Spinner v-else class="size-6" />
    </div>
    <div v-else class="workspace-layout">
      <aside class="workspace-sidebar border-r border-outline-gray-2" aria-label="Workspace navigation">
        <Sidebar class="bg-surface-gray-1">
          <button class="m-2 flex items-center gap-2.5 rounded-8 p-2 text-left hover:bg-surface-gray-2" @click="go('leads')">
            <img class="size-8 shrink-0" :src="'/assets/university_communications/images/mark.svg'" alt="" />
            <span><span class="block whitespace-nowrap text-base font-semibold">Admissions Connect</span><span class="mt-0.5 block text-sm text-ink-gray-6">Admissions workspace</span></span>
          </button>
          <nav class="flex-1 overflow-auto px-2" aria-label="Admissions pages">
            <SidebarLabel>Workspace</SidebarLabel>
            <SidebarItem v-for="[id, label, icon] in availableNav" :key="id" :label="label" :icon="`lucide-${icon}`" :active="page === id || (id === 'leads' && page === 'lead')" @click="go(id)" />
            <SidebarLabel class="mt-3">Frappe</SidebarLabel>
            <SidebarItem label="Open CRM" icon="lucide-external-link" href="/crm" />
          </nav>
          <div class="mx-2 my-2 flex items-center gap-2 border-t border-outline-gray-2 p-2 pt-3">
            <Avatar :label="boot.full_name" size="md" /><div class="min-w-0 flex-1"><div class="truncate font-medium">{{ boot.full_name }}</div><div class="mt-0.5 truncate text-sm text-ink-gray-6">{{ boot.is_manager ? 'Admissions manager' : 'Counsellor' }}</div></div><Button variant="ghost" icon="lucide-log-out" aria-label="Sign out" @click="signOut" />
          </div>
        </Sidebar>
      </aside>
      <div class="workspace-main">
        <header class="flex min-h-12 flex-wrap items-center justify-between gap-2 border-b border-outline-gray-2 px-4 py-2 sm:px-5">
          <div class="flex items-center gap-2 text-base"><Button class="mobile-nav" variant="ghost" icon="lucide-menu" aria-label="Open navigation" @click="menu = true" /><button class="text-ink-gray-6 hover:underline" @click="go('leads')">Admissions</button><Icon name="lucide-chevron-right" class="size-3.5 text-ink-gray-5" /><span class="font-medium">{{ pageTitle }}</span></div>
          <div class="flex items-center gap-2"><Badge label="Simulation mode" theme="amber" /><Button icon="lucide-refresh-cw" variant="ghost" aria-label="Refresh workspace" @click="load({ quiet: true })" /></div>
        </header>
        <main id="workspace-content" class="workspace-scroll p-4 sm:p-6" tabindex="-1">
          <Alert v-if="error" theme="red" :title="error" />
          <div v-if="busy && !data && page !== 'workflow'" class="grid place-items-center py-24"><Spinner class="size-5" /></div>
          <LeadDetail v-else-if="page === 'lead' && data" :key="leadId" :data="data" :boot="boot" :sending="sending" @action="leadAction" @send="sendMessage" @update="values => simpleAction('update_lead', { name: leadId, ...values }, 'Enquiry updated')" />
          <div v-else-if="(page === 'leads' || page === 'followups') && data" class="mx-auto flex max-w-screen-xl flex-col gap-5">
            <header class="flex flex-wrap items-start justify-between gap-3"><div><h1 class="text-2xl font-semibold">{{ page === 'leads' ? 'Admissions leads' : 'Scheduled follow-ups' }}</h1><p class="mt-1.5 text-base text-ink-gray-6">{{ page === 'leads' ? (boot.is_manager ? 'Manage enquiries across your admissions team.' : 'Manage enquiries assigned to you.') : 'Open follow-ups in due order. All times are in IST.' }}</p></div><Button v-if="page === 'leads'" variant="solid" icon-left="lucide-plus" @click="newLead">New lead</Button></header>
            <div v-if="data.stats" class="grid grid-cols-2 overflow-hidden rounded-8 border border-outline-gray-2 md:grid-cols-4" aria-label="Admissions overview">
              <div v-for="[label, count, icon] in [[boot.is_manager ? 'Team leads' : 'Assigned leads', data.stats.total, 'users'], ['Interested', data.stats.interested, 'message-circle'], ['In application', data.stats.applications, 'file-text'], ['Follow-ups due', data.stats.follow_ups, 'calendar-clock']]" :key="label" class="border-b border-r border-outline-gray-1 p-4 last:border-r-0 md:border-b-0">
                <div class="mb-3 flex items-center justify-between gap-2 text-sm text-ink-gray-6">{{ label }}<Icon :name="`lucide-${icon}`" class="size-4" /></div><div class="text-2xl font-semibold tabular-nums">{{ count }}</div>
              </div>
            </div>
            <section class="overflow-hidden rounded-8 border border-outline-gray-2">
              <div v-if="page === 'leads'" class="flex flex-wrap items-center justify-between gap-3 border-b border-outline-gray-2 p-3">
                <TabButtons v-model="filter" :options="[{ label: 'All leads', value: 'all' }, { label: 'High priority', value: 'priority' }, { label: 'Follow-ups', value: 'followups' }]" />
                <div class="flex flex-wrap gap-2"><TextInput v-model="search" type="search" icon-left="lucide-search" aria-label="Search leads" placeholder="Search leads" /><Select v-model="stage" aria-label="Admission stage" :options="[{ label: 'All stages', value: '' }, ...boot.stages]" placeholder="All stages" /></div>
              </div>
              <LeadTable v-if="rows.length" :rows="rows" :user="boot.user" />
              <div v-else class="flex flex-col items-center gap-3 px-4 py-12 text-ink-gray-6"><Icon :name="page === 'leads' ? 'lucide-users' : 'lucide-calendar-clock'" class="size-6" /><p>{{ page === 'leads' ? 'No leads match this view.' : 'No scheduled follow-ups.' }}</p></div>
              <div class="flex items-center justify-between gap-2 border-t border-outline-gray-2 px-4 py-2.5 text-sm text-ink-gray-6"><span>{{ rows.length ? `Showing ${offset + 1}–${offset + rows.length}` : '0 enquiries' }}</span><div class="flex gap-2"><Button variant="ghost" size="sm" :disabled="offset === 0" @click="paginate(-1)">Previous</Button><Button variant="ghost" size="sm" :disabled="!data.has_more" @click="paginate(1)">Next</Button></div></div>
            </section>
          </div>
          <div v-else-if="['conversations', 'calls'].includes(page) && data" class="mx-auto flex max-w-screen-xl flex-col gap-5">
            <header><h1 class="text-2xl font-semibold">{{ pageTitle }}</h1><p class="mt-1.5 text-ink-gray-6">{{ page === 'calls' ? 'Simulated call history. Audio is absent for simulated calls.' : 'Recent simulated WhatsApp and SMS requests.' }}</p></header>
            <div class="workspace-table rounded-8 border border-outline-gray-2"><table v-if="data.length"><thead><tr><th>Applicant</th><th>Channel</th><th>Status</th><th>Time (IST)</th><th v-if="page === 'calls'">Recording</th></tr></thead><tbody><tr v-for="item in data" :key="item.name"><td><a class="font-medium hover:underline" :href="`#/lead/${item.lead}`">{{ item.lead_name }}</a></td><td>{{ item.channel }}<div class="mt-1 max-w-72 truncate text-sm text-ink-gray-6">{{ item.content }}</div></td><td><Badge :label="item.state" :theme="tone(item.state)" /></td><td>{{ date(item.creation, true) }}</td><td v-if="page === 'calls'"><Badge :label="item.crm_call_log ? 'Absent' : 'Unavailable'" /></td></tr></tbody></table><div v-else class="px-4 py-12 text-center text-ink-gray-6">Open a lead to start a simulation.</div></div>
          </div>
          <div v-else-if="page === 'campaigns' && data" class="mx-auto flex max-w-screen-xl flex-col gap-5">
            <header class="flex flex-wrap justify-between gap-3"><div><h1 class="text-2xl font-semibold">Campaigns</h1><p class="mt-1.5 text-ink-gray-6">Preview eligible recipients and approve a simulated send.</p></div><Button variant="solid" icon-left="lucide-plus" @click="newCampaign">New campaign</Button></header>
            <div v-if="data.length" class="grid gap-4 lg:grid-cols-2"><section v-for="row in data" :key="row.name" class="flex flex-col gap-4 rounded-8 border border-outline-gray-2 p-4"><div class="flex items-start justify-between gap-2"><div><h2 class="text-lg font-semibold">{{ row.title }}</h2><p class="mt-1 text-sm text-ink-gray-6">{{ boot.templates.find(t => t.name === row.template)?.title || 'Message template' }}</p></div><Badge :label="row.state" :theme="tone(row.state)" /></div><div class="text-ink-gray-6">{{ row.eligible_count }} eligible · {{ row.excluded_count }} excluded</div><div class="flex flex-wrap gap-2"><Button v-if="['Draft', 'Preview'].includes(row.state)" variant="outline" @click="previewCampaign(row)">Preview audience</Button><Button v-if="row.state === 'Approved'" variant="solid" @click="simpleAction('campaigns.dispatch_campaign', { name: row.name }, 'Campaign queued')">Queue simulation</Button><Button v-if="['Approved', 'Queued'].includes(row.state)" variant="outline" theme="red" @click="simpleAction('campaigns.stop_campaign', { name: row.name }, 'Campaign stopped')">Stop campaign</Button></div></section></div>
            <p v-else class="rounded-8 border border-outline-gray-2 p-8 text-center text-ink-gray-6">Create a draft to preview your first campaign.</p>
          </div>
          <div v-else-if="page === 'providers' && data" class="mx-auto flex max-w-screen-xl flex-col gap-5">
            <header><h1 class="text-2xl font-semibold">Providers & costs</h1><p class="mt-1.5 text-ink-gray-6">Dummy provider status and queue health. Live billing is unavailable.</p></header>
            <div class="grid gap-4 md:grid-cols-3"><section v-for="item in data" :key="item.name" class="rounded-8 border border-outline-gray-2 p-4"><div class="flex items-center justify-between gap-2"><h2 class="text-lg font-semibold">{{ item.channel }}</h2><Badge :label="item.enabled ? 'Enabled' : 'Paused'" :theme="item.enabled ? 'green' : 'amber'" /></div><div class="my-4 grid grid-cols-3 gap-2 border-y border-outline-gray-2 py-4"><div v-for="[label, count] in [['Queued', item.queued], ['Uncertain', item.unknown], ['Failed', item.failed]]" :key="label"><div class="text-xl font-semibold">{{ count }}</div><div class="text-sm text-ink-gray-6">{{ label }}</div></div></div><p class="mb-3 text-sm text-ink-gray-6">Oldest queued: {{ date(item.oldest_queued, true) }}</p><Button variant="outline" @click="simpleAction('set_provider_enabled', { name: item.name, enabled: Number(!item.enabled) }, item.enabled ? 'Provider paused' : 'Provider enabled')">{{ item.enabled ? 'Pause' : 'Enable' }}</Button></section></div>
          </div>
          <div v-else-if="page === 'workflow'" class="mx-auto flex max-w-screen-lg flex-col gap-5">
            <h1 class="text-2xl font-semibold">Admissions workflow</h1><section class="divide-y divide-outline-gray-2 overflow-hidden rounded-8 border border-outline-gray-2"><div v-for="[icon, label, description] in workflow" :key="label" class="flex gap-3 p-4"><div class="grid size-8 shrink-0 place-items-center rounded-8 bg-surface-gray-2"><Icon :name="`lucide-${icon}`" class="size-4" /></div><div><h2 class="font-semibold">{{ label }}</h2><p class="mt-1.5 text-ink-gray-6">{{ description }}</p></div></div></section>
          </div>
        </main>
      </div>
    </div>
    <Dialog v-model:open="menu" title="Workspace"><div class="flex flex-col gap-1"><SidebarItem v-for="[id, label, icon] in availableNav" :key="id" :label="label" :icon="`lucide-${icon}`" :active="page === id" @click="go(id)" /><SidebarItem label="Open Frappe CRM" icon="lucide-external-link" href="/crm" /><SidebarItem label="Sign out" icon="lucide-log-out" @click="signOut" /></div></Dialog>
    <WorkspaceDialog :dialog="modal" @close="modal = null" @saved="modal = null" />
    <div v-if="feedback" class="fixed bottom-4 right-4 z-50 w-[min(24rem,calc(100vw-2rem))] shadow-lg" role="status"><Alert :theme="feedback.theme" :title="feedback.message" /></div>
  </FrappeUIProvider>
</template>
