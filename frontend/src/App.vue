<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Alert, Avatar, Badge, Button, Dialog, Dropdown, FrappeUIProvider, Icon,
  Sidebar, SidebarItem, SidebarLabel, Spinner,
} from 'frappe-ui'
import LeadTable from './LeadTable.vue'
import LeadsPage from './LeadsPage.vue'
import CounsellorDashboard from './CounsellorDashboard.vue'
import CallHistory from './CallHistory.vue'
import DistributionDialog from './DistributionDialog.vue'
import NotificationCenter from './NotificationCenter.vue'
import WorkspaceDialog from './WorkspaceDialog.vue'
import WorkspaceErrorBoundary from './WorkspaceErrorBoundary.vue'
import ConversationsPage from './ConversationsPage.vue'
import WorkflowPage from './WorkflowPage.vue'
import { call } from './api'

import { navigation } from './router'
import { startWorkspaceRealtime } from './workspaceRealtime'
import { workspaceCommands } from './searchCommands'
import { callDrafts, drafts } from './leadWorkspace'

const LeadDetail = defineAsyncComponent(() => import('./LeadDetail.vue'))
const CallConsole = defineAsyncComponent(() => import('./CallConsole.vue'))
const CallCenter = defineAsyncComponent(() => import('./CallCenter.vue'))
const WorkspaceSearch = defineAsyncComponent(() => import('./WorkspaceSearch.vue'))
const ReferencePanel = defineAsyncComponent(() => import('./ReferencePanel.vue'))
const PerformanceView = defineAsyncComponent(() => import('./PerformanceView.vue'))
const ManagerDashboard = defineAsyncComponent(() => import('./ManagerDashboard.vue'))
const CampaignsPage = defineAsyncComponent(() => import('./CampaignsPage.vue'))
const ProvidersPage = defineAsyncComponent(() => import('./ProvidersPage.vue'))
const DeveloperReference = defineAsyncComponent(() => import('./DeveloperReference.vue'))

const router = useRouter()
const currentRoute = useRoute()
const navigatorPlatform = navigator.platform
const boot = ref(null)
const page = ref('leads')
const leadId = ref('')
const busy = ref(false)
const sending = ref(false)
const error = ref('')
const feedback = ref(null)
const modal = ref(null)
const menu = ref(false)
const searchOpen = ref(false)
const data = ref(null)
const leadListRevision = ref(0)
const productivityRevision = ref(0)
const recentLeads = ref([])
const recentIds = ref([])
const offset = ref(0)
const distribution = ref(null)
const consoleCall = ref(null)
const activeVoice = ref(null)
const performanceRevision = ref(0)
const analyticsRevision = ref(0)
const campaignRevision = ref(0)
const inboxRevision = ref(0)
const notificationRevision = ref(0)
const referenceRevision = ref(0)
const referenceLead = ref('')
const availableNav = computed(() => navigation
  .filter(([id]) => id !== 'today' || !boot.value?.is_manager)
  .filter(item => !item[3] || boot.value?.is_manager)
  .map(item => item[0] === 'performance' ? [item[0], boot.value?.is_manager ? 'Team performance' : 'My performance', item[2]] : item))
const pageTitle = computed(() => page.value === 'lead' ? data.value?.lead?.lead_name || 'Enquiry'
  : availableNav.value.find(x => x[0] === page.value)?.[1] || { task: 'Follow-up', search: 'Search' }[page.value] || 'Leads')
const rows = computed(() => data.value?.items || [])
const profileOptions = [
  { label: 'My Frappe profile', icon: 'lucide-user', onClick: () => { location.href = '/app/user/' + encodeURIComponent(boot.value.user) } },
  { label: 'Sign out', icon: 'lucide-log-out', onClick: signOut },
]
let pageRequest
let feedbackTimer
let pollTimer
let stopRealtime
let readingActive = false
const pendingSends = new Map()

function notify(message, theme = 'green') {
  feedback.value = { message, theme }
  clearTimeout(feedbackTimer)
  feedbackTimer = setTimeout(() => feedback.value = null, 5500)
}

function go(destination) {
  menu.value = false
  if (typeof destination === 'object') return router.push(destination)
  const [name, id] = destination.split('/')
  return router.push({ name, ...(id ? { params: { id } } : {}) })
}

function openLeadPanel({ lead, panel }) {
  go({ name: 'lead', params: { id: lead }, query: { panel } })
}

function openSearchResult(destination) {
  searchOpen.value = false
  if (typeof destination === 'string') return location.assign(destination)
  return go(destination)
}

function searchShortcut(event) {
  if (!boot.value || event.isComposing || !(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== 'k') return
  event.preventDefault()
  if (!event.repeat) searchOpen.value = !searchOpen.value
}

const searchCommands = computed(() => workspaceCommands({
  navigation: availableNav.value, page: page.value, lead: data.value?.lead, boot: boot.value, routeQuery: currentRoute.query,
}))

async function runSearchCommand(command) {
  searchOpen.value = false
  if (command.action === 'new-lead') return newLead()
  if (command.action === 'refresh') return refreshWorkspace(new Set(['all']))
  const lead = page.value === 'lead' ? data.value?.lead : null
  if (!lead) return
  if (command.action === 'stage') return updateLead({ stage: command.value })
  if (command.action.startsWith('copy-')) {
    const value = { 'copy-id': lead.name, 'copy-link': location.origin + '/admissions#/lead/' + encodeURIComponent(lead.name),
      'copy-email': lead.email, 'copy-phone': lead.mobile_no }[command.action]
    try { await navigator.clipboard.writeText(value); notify('Copied to clipboard') }
    catch { notify('Clipboard access is unavailable.', 'red') }
    return
  }
  return leadAction(command.action)
}

function focusWorkspace() {
  document.getElementById('workspace-content')?.focus()
}

function keepDrafts(event) {
  const writing = [...drafts.values()].some(draft => draft.reply?.trim() || draft.attachment || draft.template)
    || [...callDrafts.values()].some(draft => draft.note || draft.outcome || draft.followUp || draft.nextAction)
  if (writing) {
    event.preventDefault()
    event.returnValue = ''
  }
}

function route() {
  if (!boot.value) return
  if (currentRoute.meta.manager && !boot.value.is_manager) {
    router.replace({ name: 'leads' })
    return
  }
  const requestedPage = currentRoute.name === 'campaign' ? 'campaigns' : currentRoute.name
  const id = currentRoute.params.id
  const previousPage = page.value
  const previousLead = leadId.value
  page.value = requestedPage === 'search' || (['lead', 'task'].includes(requestedPage) && id) ? requestedPage
    : availableNav.value.some(x => x[0] === requestedPage) ? requestedPage : 'leads'
  leadId.value = page.value === 'lead' ? id : ''
  if ((page.value === 'lead' && previousPage === 'lead' && previousLead === leadId.value)
    || (page.value === previousPage && ['campaigns', 'conversations'].includes(page.value))) return
  offset.value = 0
  data.value = null
  distribution.value = null
  referenceLead.value = ''
  clearTimeout(pollTimer)
  load()
}

function refreshWorkspace(scopes) {
  const all = scopes.has('all')
  const communication = scopes.has('communication')
  const workflow = scopes.has('workflow')
  const access = scopes.has('access')
  if (all || access || scopes.has('notifications')) notificationRevision.value++
  if (all || communication || access || scopes.has('voice')) pollActiveCall()
  if (access && consoleCall.value) {
    const active = consoleCall.value
    const target = active.lead?.name || active.initial?.lead
    if (target) call('lead_workspace.recent_leads', { names: JSON.stringify([target]) }).then(rows => {
      if (!rows.length && consoleCall.value === active) consoleCall.value = null
    }).catch(() => {})
  }
  if (all || access || workflow || communication || (scopes.has('campaigns') && page.value === 'campaigns')) {
    load({ quiet: true })
  }
}

async function load({ quiet = false } = {}) {
  pageRequest?.abort()
  const request = new AbortController()
  pageRequest = request
  const read = (method, args) => call(method, args, false, { signal: request.signal })
  if (!quiet || !data.value) busy.value = true
  error.value = ''
  try {
    let result
    if (page.value === 'leads') leadListRevision.value++
    else if (page.value === 'lead') {
      const [detail, calls] = await Promise.all([
        read('lead_detail', { name: leadId.value }),
        read('calls.history', { lead: leadId.value }),
      ])
      result = { ...detail, calls }
    }
    else if (page.value === 'conversations') inboxRevision.value++
    else if (page.value === 'calls') {
      result = await read('calls.history')
      if (!quiet && typeof currentRoute.query.call === 'string') {
        const name = currentRoute.query.call
        const record = result.items.find(row => row.call_log === name) || await read('calls.lookup', { name })
        if (pageRequest === request) openCall(record)
      }
    }
    else if (page.value === 'followups' && boot.value.is_manager) result = await read('list_leads', { followups: 1, offset: offset.value })
    else if (['today', 'followups', 'task'].includes(page.value)) {
      productivityRevision.value++
      if (page.value === 'today' && recentIds.value.length) {
        const recent = await read('lead_workspace.recent_leads', { names: JSON.stringify(recentIds.value) })
        if (pageRequest === request) recentLeads.value = recent
      }
    }
    else if (page.value === 'performance') performanceRevision.value++
    else if (page.value === 'analytics') analyticsRevision.value++
    else if (page.value === 'reference') referenceRevision.value++
    else if (page.value === 'campaigns') {
      result = await read('campaigns.list_campaigns')
      if (pageRequest === request) campaignRevision.value++
    }
    else if (page.value === 'providers') result = await read('diagnostics.health')
    if (pageRequest === request) {
      data.value = result
      if (page.value === 'lead' && result?.lead) {
        const { name } = result.lead
        recentIds.value = [name, ...recentIds.value.filter(id => id !== name)].slice(0, 8)
        try { sessionStorage.setItem('uc-recent-ids:' + boot.value.user, JSON.stringify(recentIds.value)) } catch { /* optional storage */ }
      }
    }
  } catch (err) {
    if (pageRequest === request && !request.signal.aborted) {
      error.value = err.message
      if (page.value === 'lead') {
        data.value = null
        recentLeads.value = recentLeads.value.filter(row => row.name !== leadId.value)
      }
    }
  } finally {
    if (pageRequest === request) busy.value = false
  }
}

watch(() => currentRoute.fullPath, route)

onMounted(async () => {
  window.addEventListener('beforeunload', keepDrafts)
  window.addEventListener('keydown', searchShortcut)
  busy.value = true
  try {
    boot.value = await call('bootstrap')
    try { recentIds.value = JSON.parse(sessionStorage.getItem('uc-recent-ids:' + boot.value.user)) || [] } catch { /* optional storage */ }
    route()
    pollActiveCall()
    stopRealtime = startWorkspaceRealtime(boot.value, refreshWorkspace)
  }
  catch (err) { error.value = err.message; busy.value = false }
})
onUnmounted(() => {
  window.removeEventListener('beforeunload', keepDrafts)
  window.removeEventListener('keydown', searchShortcut)
  pageRequest?.abort()
  for (const timer of [feedbackTimer, pollTimer]) clearTimeout(timer)
  stopRealtime?.()
})

function paginate(direction) {
  offset.value = Math.max(0, offset.value + direction * 50)
  load({ quiet: true })
}
async function distributed(count) {
  distribution.value = null
  offset.value = 0
  notify(`${count} ${count === 1 ? 'lead' : 'leads'} assigned`)
  await load({ quiet: true })
}

function openCall(record = null) {
  const detail = page.value === 'lead' && (!record || record.lead === leadId.value) ? data.value : null
  const voice = detail?.endpoints.find(item => item.channel === 'Voice')
  if (!record && activeVoice.value?.active[0]) {
    openCall(activeVoice.value.active[0])
    return
  }
  consoleCall.value = {
    lead: detail?.lead, initial: record,
    blocked: record ? '' : voice?.blocked_reason || (voice ? '' : 'A verified voice endpoint is required.'),
    outcomes: detail?.calls?.outcomes || activeVoice.value?.outcomes || data.value?.outcomes || [],
    stages: boot.value.stages, lostReasons: boot.value.lost_reasons, device: activeVoice.value?.device, agent: boot.value.full_name,
    recipient: record?.recipient || voice?.phone_e164, endpoint: voice?.name,
  }
}

async function pollActiveCall() {
  if (readingActive || document.hidden) return
  readingActive = true
  try {
    activeVoice.value = await call('calls.call_center')
  } catch { /* preserve the last known state until the next poll */ }
  finally { readingActive = false }
}

function callChanged(message) {
  if (message) notify(message)
  load({ quiet: true })
  pollActiveCall()
}

function refreshCommunication(lead) {
  load({ quiet: true })
  if (lead === leadId.value) followReceipt(lead)
}

async function refreshTemplates() {
  try { boot.value.templates = await call('approved_templates') }
  catch (err) { notify(err.message, 'red') }
}

function followReceipt(id, tries = 0) {
  clearTimeout(pollTimer)
  pollTimer = setTimeout(async () => {
    if (id !== leadId.value && !(page.value === 'conversations' && currentRoute.query.lead === id)) return
    await load({ quiet: true })
    if (tries < 5 && data.value?.outbox?.some(item => ['Queued', 'Dispatching', 'Accepted'].includes(item.state))) followReceipt(id, tries + 1)
  }, 1500)
}
async function sendMessage(args, reset, lead = leadId.value) {
  if (sending.value) return
  const signature = JSON.stringify({ lead, ...args })
  if (!pendingSends.has(signature)) pendingSends.set(signature, crypto.randomUUID())
  sending.value = true
  try {
    await call('send_message', { lead, ...args, idempotency_key: pendingSends.get(signature) }, true)
    pendingSends.delete(signature)
    reset()
    notify('Message queued for simulation')
    await load({ quiet: true })
    followReceipt(lead)
  } catch (err) {
    notify(err.message, 'red')
    if (lead === leadId.value || currentRoute.query.lead === lead) await load({ quiet: true })
  }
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
    const matches = result.possible_matches || 0
    notify(matches ? `Enquiry saved · ${matches} possible ${matches === 1 ? 'match' : 'matches'}` : 'Enquiry saved', matches ? 'amber' : 'green')
    go(`lead/${result.name}`)
  })
}

async function leadAction(action, target, lead = leadId.value) {
  const event_key = crypto.randomUUID()
  try {
    if (action === 'schedule') {
      openDialog('Schedule follow-up', null, [
        { key: 'kind', label: 'Type', type: 'select', value: 'Follow-up', options: ['Follow-up', 'Callback', 'Appointment', 'Application deadline', 'Missing documents'] },
        { key: 'due', label: 'Due date and time (IST)', type: 'datetime', required: true },
        { key: 'priority', label: 'Priority', type: 'select', value: 'Medium', options: ['High', 'Medium', 'Low'] },
        { key: 'notes', label: 'Notes', type: 'textarea' },
      ], 'Save follow-up', values => mutate('productivity.create_task', { lead, ...values, request_key: event_key }, 'Follow-up scheduled'))
    }
    if (action === 'note') openDialog('Save a counselling note', 'Set a follow-up time to create an assigned reminder.', [
      { key: 'content', label: 'Counselling note', type: 'textarea', required: true },
      { key: 'follow_up', label: 'Follow-up time (IST)', type: 'datetime' },
    ], 'Save note', values => mutate('add_note', { lead, content: values.content, follow_up: values.follow_up ? values.follow_up.replace('T', ' ') : null }, 'Note saved'))
    if (action === 'profile') editApplicant()
    if (action === 'call') openCall(target)
    if (action === 'reference') referenceLead.value = lead
    if (action === 'consent') {
      const revoke = target.has_consent
      openDialog(revoke ? `Revoke ${target.channel} consent` : `Record ${target.channel} consent`, revoke ? 'Queued requests for this channel will be suppressed.' : 'Record the applicant’s permission for admissions updates to this verified recipient.', [
        { key: 'source', label: 'Consent source', required: true, maxlength: 140 },
        { key: 'evidence', label: 'Evidence', type: 'textarea', required: true, maxlength: 1000 },
      ], 'Save consent evidence', values => mutate('record_consent', { lead, channel: target.channel, recipient: target.name, action: revoke ? 'Revoke' : 'Grant', ...values, event_key }, 'Consent evidence saved'))
    }
    if (action === 'verify_recipient') openDialog('Verify recipient', `Record how you confirmed ${target.phone_e164} belongs to the expected recipient.`, [
      { key: 'evidence', label: 'Verification evidence', type: 'textarea', required: true, maxlength: 1000 },
    ], 'Verify recipient', values => mutate('consent.verify_recipient', { lead, endpoint: target.name, ...values }, 'Recipient verified'))
    if (action === 'correct_recipient') openDialog('Correct channel recipient', 'Verify the new number and record consent before contacting it.', [
      { key: 'phone', label: 'New phone number', type: 'tel', required: true },
      { key: 'evidence', label: 'Correction reason', type: 'textarea', required: true, maxlength: 1000 },
    ], 'Save recipient', values => mutate('consent.correct_recipient', { lead, channel: target.channel, endpoint: target.name, ...values }, 'Recipient updated'))
    if (action === 'cancel') await mutate('cancel_intent', { name: target.name }, 'Queued request cancelled')
    if (action === 'sms_retry') {
      await mutate('sms.retry', { name: target.name }, 'SMS retry queued for simulation')
      followReceipt(lead)
    }
    if (action === 'complete') openDialog('Complete follow-up', null, [
      { key: 'outcome', label: 'Outcome', type: 'textarea', maxlength: 500 },
    ], 'Complete task', values => mutate('complete_task', { name: target.name, ...values }, 'Follow-up completed'))
    if (action === 'reassign') {
      const team = await call('team_members')
      openDialog('Reassign enquiry', 'Open follow-ups move with the enquiry.', [
        { key: 'assigned_to', label: 'Counsellor', type: 'select', value: data.value.lead.lead_owner, options: team.map(x => ({ label: x.full_name, value: x.name })), required: true },
      ], 'Reassign', values => mutate('update_lead', { name: lead, ...values }, 'Enquiry reassigned'))
    }
  } catch (err) { notify(err.message, 'red') }
}

function updateLead(values) {
  const name = leadId.value
  if (values.stage === 'Not interested') {
    openDialog('Close enquiry', 'Select a reason to record with this stage change.', [
      { key: 'lost_reason', label: 'Reason', type: 'select', options: boot.value.lost_reasons, required: true },
    ], 'Close enquiry', ({ lost_reason }) => mutate('update_lead', { name, ...values, lost_reason }, 'Enquiry updated'))
    return
  }
  simpleAction('update_lead', { name, ...values }, 'Enquiry updated')
}

function editApplicant() {
  const lead = data.value.lead
  const fields = [
    ['uc_programme', 'Programme', 'text', 120, true],
    ['uc_cycle', 'Admission intake', 'text', 40, true],
    ['uc_city', 'Location'], ['uc_campus', 'Preferred campus'], ['uc_source_label', 'Enquiry source'],
    ['uc_previous_institution', 'Previous institution', 'text', 140],
    ['uc_qualification', 'Qualification'], ['uc_academic_background', 'Academic background', 'textarea', 1000],
    ['uc_academic_score', 'Academic score', 'text', 40],
    ['uc_guardian_role', 'Alternate contact role', 'select', 20, false, ['', 'Parent', 'Guardian']],
    ['uc_guardian_name', 'Alternate contact name'], ['uc_guardian_phone', 'Alternate contact phone', 'tel', 40],
    ['uc_contact_preference', 'Preferred channel', 'select', 20, false, ['', 'WhatsApp', 'SMS', 'Voice']],
    ['uc_scholarship_interest', 'Scholarship interest', 'select', 1, false, [{ label: 'No', value: '0' }, { label: 'Yes', value: '1' }]],
    ['uc_document_status', 'Document status', 'select', 20, false, ['', 'Pending', 'Received', 'Verified']],
    ['uc_next_action', 'Next action', 'text', 140],
  ].map(([key, label, type, maxlength, required, options]) => ({
    key, label, type, maxlength: maxlength || 80, required, options,
    value: key === 'uc_scholarship_interest' ? String(lead[key] || 0) : lead[key] || '',
  }))
  openDialog('Edit applicant details', 'Use fictional records. Channel recipient and consent are managed in the communications panels.', fields, 'Save details',
    details => mutate('lead_workspace.save_profile', { name: lead.name, details }, 'Applicant details saved'))
}

async function simpleAction(method, args, message) {
  try { await mutate(method, args, message) } catch (err) { notify(err.message, 'red') }
}

async function signOut() {
  await fetch('/api/method/logout', { method: 'POST', headers: { 'X-Frappe-CSRF-Token': document.querySelector('meta[name="csrf-token"]').content } })
  location.href = '/login?redirect-to=/admissions'
}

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
          <Button variant="ghost" class="workspace-content-button m-2 !h-auto !justify-start gap-2.5 p-2 text-left" @click="go('leads')">
            <img class="size-8 shrink-0" :src="'/assets/university_communications/images/mark.svg'" alt="" />
            <span><span class="block whitespace-nowrap text-base font-semibold">Admissions Connect</span><span class="mt-0.5 block text-sm text-ink-gray-6">Madhav University</span></span>
          </Button>
          <nav class="flex-1 overflow-auto px-2" aria-label="Admissions pages">
            <SidebarLabel>Workspace</SidebarLabel>
            <SidebarItem label="Search" icon="lucide-search" aria-label="Open command palette"
              :title="`Search workspace (${/Mac|iPad/.test(navigatorPlatform) ? '⌘' : 'Ctrl'} K)`" @click="searchOpen = true" />
            <SidebarItem v-for="[id, label, icon] in availableNav" :key="id" :label="label" :icon="icon" :active="page === id || (id === 'leads' && page === 'lead')" @click="go(id)" />
            <SidebarLabel class="mt-3">Frappe</SidebarLabel>
            <SidebarItem label="Open CRM" icon="lucide-external-link" href="/crm" />
          </nav>
          <div class="mx-2 my-2 border-t border-outline-gray-2 pt-2">
            <Dropdown :options="profileOptions" side="top" align="start">
              <template #trigger>
                <Button variant="ghost" class="workspace-content-button !h-auto w-full !justify-start gap-2 p-2 text-left" aria-label="Profile menu">
                  <Avatar :label="boot.full_name" size="md" />
                  <span class="min-w-0 flex-1">
                    <span class="block truncate font-medium">{{ boot.full_name }}</span>
                    <span class="mt-0.5 block truncate text-sm text-ink-gray-6">{{ boot.is_manager ? 'Admissions manager' : 'Counsellor' }}</span>
                  </span>
                  <Icon class="size-4 shrink-0 text-ink-gray-6" name="lucide-chevrons-up-down" />
                </Button>
              </template>
            </Dropdown>
          </div>
        </Sidebar>
      </aside>
      <div class="workspace-main">
        <header class="flex min-h-12 flex-wrap items-center justify-between gap-2 border-b border-outline-gray-2 px-4 py-2 sm:px-5">
          <div class="flex items-center gap-2 text-base"><Button class="mobile-nav" variant="ghost" icon="lucide-menu" aria-label="Open navigation" @click="menu = true" /><Button variant="ghost" size="sm" class="!px-1" @click="go('leads')">Admissions</Button><Icon name="lucide-chevron-right" class="size-3.5 text-ink-gray-5" /><span class="font-medium">{{ pageTitle }}</span></div>
          <div class="flex items-center gap-2">
            <CallCenter v-if="boot.mode === 'Dummy'" :snapshot="activeVoice" :manager="boot.is_manager" @open="openCall" @changed="callChanged()" />
            <Badge v-if="boot.mode === 'Dummy'" label="Demo mode" theme="amber" />
            <Button icon="lucide-search" variant="ghost" aria-label="Search workspace" title="Search workspace (Ctrl/⌘ + K)" @click="searchOpen = true" />
            <NotificationCenter :revision="notificationRevision" @open="go" />
            <Button icon="lucide-refresh-cw" variant="ghost" aria-label="Refresh workspace" @click="refreshWorkspace(new Set(['all']))" />
          </div>
        </header>
        <main id="workspace-content" class="workspace-scroll p-4 sm:p-6" tabindex="-1">
          <Alert v-if="error" theme="red" :title="error" />
          <WorkspaceErrorBoundary :key="page">
            <WorkspaceSearch v-if="page === 'search'" full :initial-query="currentRoute.query.q" :initial-entity="currentRoute.query.entity" @navigate="openSearchResult" />
            <PerformanceView v-else-if="page === 'performance'" :manager="boot.is_manager" :stages="boot.stages" :revision="performanceRevision" @notice="notify" />
            <ManagerDashboard v-else-if="page === 'analytics'" :revision="analyticsRevision" @open-lead="id => go({ name: 'lead', params: { id } })" />
            <div v-else-if="page === 'reference'" class="mx-auto grid max-w-screen-xl gap-5">
              <header><h1 class="text-2xl font-semibold">Reference library</h1><p class="mt-1.5 text-ink-gray-6">Find programme details, shared guidance and your personal notes.</p></header>
              <ReferencePanel :key="currentRoute.fullPath" :manager="boot.is_manager" :revision="referenceRevision"
                :initial-resource="currentRoute.query.resource || currentRoute.query.note" :initial-search="currentRoute.query.search" :initial-programme="currentRoute.query.programme"
                :personal-note="!!currentRoute.query.note || currentRoute.query.create === 'note'" :create-note="currentRoute.query.create === 'note'" :initial-archived="currentRoute.query.archived" />
            </div>
            <CounsellorDashboard v-else-if="page === 'today' || page === 'task' || (page === 'followups' && !boot.is_manager)"
              :tasks-only="page !== 'today'" :task-id="page === 'task' ? currentRoute.params.id : ''"
              :recent-leads="recentLeads" :revision="productivityRevision" @open-lead="openLeadPanel" @open-performance="go('performance')" />
            <LeadsPage v-else-if="page === 'leads'" :boot="boot" :revision="leadListRevision" :initial-filters="currentRoute.query" @new="newLead" @distribute="distribution = $event" @notice="notify" />
            <div v-else-if="busy && !data && page !== 'workflow'" class="grid place-items-center py-24"><Spinner class="size-5" /></div>
            <LeadDetail v-else-if="page === 'lead' && data" :key="leadId" :initial-panel="currentRoute.query.panel" :panel-jump="currentRoute.query.jump" :data="data" :boot="boot" :sending="sending" @action="leadAction" @send="sendMessage" @refresh="refreshCommunication" @templates="refreshTemplates" @update="updateLead" />
            <div v-else-if="page === 'followups' && data" class="mx-auto grid max-w-screen-xl gap-5">
              <header><h1 class="text-2xl font-semibold">Scheduled follow-ups</h1><p class="mt-1.5 text-ink-gray-6">Open follow-ups in due order. All times are in IST.</p></header>
              <section class="rounded-8 border border-outline-gray-2">
                <LeadTable v-if="rows.length" :rows="rows" :user="boot.user" />
                <p v-else class="p-8 text-center text-ink-gray-6">No scheduled follow-ups.</p>
                <div class="flex justify-end gap-2 border-t border-outline-gray-2 p-2">
                  <Button variant="ghost" :disabled="offset === 0" @click="paginate(-1)">Previous</Button>
                  <Button variant="ghost" :disabled="!data.has_more" @click="paginate(1)">Next</Button>
                </div>
              </section>
            </div>
            <CallHistory v-else-if="page === 'calls' && data" :items="data.items" @open="openCall" />
            <ConversationsPage v-else-if="page === 'conversations'" :boot="boot" :sending="sending" :revision="inboxRevision"
              :lead="currentRoute.query.lead" :channel="currentRoute.query.channel"
              @select="row => go({ name: 'conversations', query: row ? { lead: row.lead, channel: row.channel } : {} })"
              @action="leadAction" @send="sendMessage" @templates="refreshTemplates" @refresh="refreshCommunication" @open-lead="openLeadPanel" />
            <CampaignsPage v-else-if="page === 'campaigns' && data" :campaign-id="currentRoute.params.id" :rows="data" :boot="boot"
              :refresh-key="campaignRevision" :create-requested="currentRoute.query.create === '1'" @open="id => go(id ? { name: 'campaign', params: { id } } : { name: 'campaigns' })"
              @refresh="load({ quiet: true })" />
            <ProvidersPage v-else-if="page === 'providers' && data" :data="data" :templates="boot.templates" @refresh="load" @toggle="item => simpleAction('set_provider_enabled', { name: item.name, enabled: Number(!item.enabled) }, item.enabled ? 'Provider paused' : 'Provider enabled')" />
            <DeveloperReference v-else-if="page === 'developer'" />
            <WorkflowPage v-else-if="page === 'workflow'" />
          </WorkspaceErrorBoundary>
        </main>
      </div>
    </div>
    <Dialog v-model:open="menu" title="Workspace"><div class="flex flex-col gap-1"><SidebarItem v-for="[id, label, icon] in availableNav" :key="id" :label="label" :icon="icon" :active="page === id" @click="go(id)" /><SidebarItem label="Open Frappe CRM" icon="lucide-external-link" href="/crm" /><SidebarItem label="Sign out" icon="lucide-log-out" @click="signOut" /></div></Dialog>
    <WorkspaceSearch v-if="searchOpen" open :commands="searchCommands" :recent="recentIds" :on-lead-list="page === 'leads'"
      @close="searchOpen = false" @navigate="openSearchResult" @command="runSearchCommand" />
    <WorkspaceDialog :dialog="modal" @close="modal = null" @saved="modal = null" />
    <DistributionDialog v-if="distribution" :leads="distribution" @close="distribution = null" @distributed="distributed" />
    <CallConsole v-if="consoleCall" :key="consoleCall.initial?.id || consoleCall.lead?.name" v-bind="consoleCall" @close="consoleCall = null" @changed="callChanged" @shared="refreshCommunication" />
    <Dialog v-if="referenceLead" :open="true" title="Counselling reference" size="3xl" @update:open="open => !open && (referenceLead = '')">
      <div class="max-h-[65dvh] overflow-y-auto">
        <ReferencePanel :lead-id="referenceLead" allow-interest @queued="refreshCommunication(referenceLead)" @interest="load({ quiet: true })" @note-saved="load({ quiet: true })" />
      </div>
    </Dialog>
    <div v-if="feedback" class="fixed bottom-4 right-4 z-50 w-[min(24rem,calc(100vw-2rem))] shadow-lg" role="status"><Alert :theme="feedback.theme" :title="feedback.message" /></div>
  </FrappeUIProvider>
</template>
