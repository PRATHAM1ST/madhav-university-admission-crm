<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Alert, Badge, Button, Spinner } from 'frappe-ui'
import { call, date, tone } from './api'

const props = defineProps({ campaignId: String, boot: Object, rows: Array, refreshKey: [Number, String] })
const emit = defineEmits(['open', 'refresh'])
const detail = ref(null)
const draft = ref(null)
const audienceOptions = ref({})
const rowsFilter = ref('')
const recipientFilter = ref('')
const pendingAction = ref('')
const rejectionReason = ref('')
const loading = ref(false)
const busy = ref(false)
const error = ref('')
const notice = ref('')
let request
let originalDraft = ''
const draftChanged = () => draft.value && JSON.stringify(draft.value) !== originalDraft
const removeGuard = useRouter().beforeEach(() => !draftChanged() || window.confirm('Discard unsaved campaign changes?'))

function warnOnUnload(event) {
  if (draftChanged()) {
    event.preventDefault()
    event.returnValue = ''
  }
}
window.addEventListener('beforeunload', warnOnUnload)

const channels = ['WhatsApp', 'SMS']
const audienceFields = [
  ['programme', 'Programme'], ['intake', 'Admission intake'], ['stage', 'Lead stage'],
  ['enquiry_source', 'Enquiry source'], ['location', 'Location'], ['counsellor', 'Counsellor'],
]
const campaign = computed(() => detail.value?.campaign)
const templateOptions = computed(() => (props.boot?.templates || []).filter(row => row.channel === draft.value?.channel))
const draftTemplate = computed(() => templateOptions.value.find(row => row.name === draft.value?.template))
const isMaker = computed(() => [campaign.value?.created_by, campaign.value?.prepared_by].includes(props.boot?.user))
const canEdit = computed(() => campaign.value && !['Queued', 'Stopped'].includes(campaign.value.state))
const inReview = computed(() => campaign.value?.state === 'Preview' && !!detail.value?.template)
const showDelivery = computed(() => !!campaign.value?.queued_at || campaign.value?.state === 'Queued')
const processTotal = computed(() => detail.value?.items.length || 0)
const processed = computed(() => processTotal.value - (detail.value?.delivery.active || 0))
const previewExample = computed(() => detail.value?.items.find(row => row.rendered_message)?.rendered_message || detail.value?.template.body)
const visibleCampaigns = computed(() => (props.rows || []).filter(row =>
  [row.title, row.channel, row.state, row.purpose].some(value => value?.toLowerCase().includes(rowsFilter.value.toLowerCase())),
))
const visibleRecipients = computed(() => (detail.value?.items || []).filter(row => !recipientFilter.value ||
  (row.delivery_state || row.eligibility_state) === recipientFilter.value,
))
const recipientStates = computed(() => [...new Set((detail.value?.items || []).map(row => row.delivery_state || row.eligibility_state))])
const audienceSummary = computed(() => {
  const filters = detail.value?.audience_filters
  if (!filters) return detail.value?.audience_leads.length ? [['Selection', detail.value.audience_leads.length + ' fixed leads']] : []
  return [...audienceFields, ['last_contact_from', 'Last contact from'], ['last_contact_through', 'Last contact through'],
    ['consent_eligibility', 'Consent eligibility']].filter(([key]) => filters[key]).map(([key, label]) => [label, filters[key]])
})
const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })

function status(row) {
  if (row.state === 'Approved' && row.scheduled_at) return 'Scheduled'
  if (row.state === 'Queued' && row.completed_at) return 'Completed'
  if (row.state === 'Preview' && row.review_requested_at) return 'Awaiting review'
  return row.state
}

async function load(id = props.campaignId) {
  request?.abort()
  if (!id) return
  const current = new AbortController()
  request = current
  loading.value = !detail.value
  try {
    const result = await call('campaigns.get_campaign', { name: id }, false, { signal: current.signal })
    if (request === current && !current.signal.aborted) detail.value = result
  } catch (err) {
    if (request === current && !current.signal.aborted) error.value = err.message
  } finally {
    if (request === current) loading.value = false
  }
}

watch(() => props.campaignId, id => {
  if (detail.value?.campaign.name !== id) detail.value = null
  draft.value = null
  pendingAction.value = ''
  recipientFilter.value = ''
  error.value = ''
  notice.value = ''
  load(id)
}, { immediate: true })
watch(() => props.refreshKey, () => { if (!busy.value) load() })
onUnmounted(() => {
  removeGuard()
  request?.abort()
  window.removeEventListener('beforeunload', warnOnUnload)
})

async function edit() {
  const row = campaign.value
  const legacyLeads = detail.value?.audience_leads || []
  draft.value = {
    title: row?.title || '', purpose: row?.purpose || '', channel: row?.channel || 'WhatsApp',
    template: row?.template || '', scheduled_at: row?.scheduled_at?.replace(' ', 'T').slice(0, 16) || '',
    filters: { ...Object.fromEntries(audienceFields.map(([key]) => [key, ''])), consent_eligibility: '',
      ...(detail.value?.audience_filters || {}) },
    fixedLeads: detail.value?.audience_filters == null && legacyLeads.length ? legacyLeads : [],
  }
  originalDraft = JSON.stringify(draft.value)
  error.value = ''
  if (!Object.keys(audienceOptions.value).length) {
    try { audienceOptions.value = await call('campaigns.audience_options') }
    catch (err) { if (draft.value) error.value = err.message }
  }
}

function selections(key) {
  const options = (audienceOptions.value[key] || []).map(value =>
    key === 'counsellor' ? { name: value.name, label: value.full_name || value.name } : { name: value, label: value },
  )
  const selected = draft.value?.filters[key]
  return selected && !options.some(option => option.name === selected) ? [{ name: selected, label: selected }, ...options] : options
}

async function save() {
  const originalId = props.campaignId
  const { fixedLeads, filters, ...values } = draft.value
  const args = { ...values, ...(fixedLeads.length ? { leads: fixedLeads } : { filters }), ...(originalId ? { name: originalId } : {}) }
  busy.value = true
  error.value = ''
  try {
    const result = await call('campaigns.save_campaign', args, true)
    emit('refresh')
    if (props.campaignId !== originalId) return
    draft.value = null
    if (result.name !== originalId) emit('open', result.name)
    else await load()
    notice.value = 'Campaign draft saved.'
  } catch (err) {
    if (props.campaignId === originalId) error.value = err.message
  } finally {
    busy.value = false
  }
}

async function action(method, message, values = {}) {
  const name = props.campaignId
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await call('campaigns.' + method, { name, ...values }, true)
    emit('refresh')
    if (name !== props.campaignId) return
    notice.value = message
    pendingAction.value = ''
    rejectionReason.value = ''
    recipientFilter.value = ''
    await load(name)
  } catch (err) {
    if (name === props.campaignId) error.value = err.message
  } finally {
    busy.value = false
  }
}

function review(method, message) {
  return action(method, message, {
    snapshot_hash: detail.value.snapshot_hash,
    ...(method === 'reject_campaign' ? { reason: rejectionReason.value } : {}),
  })
}
</script>

<template>
  <section class="mx-auto grid max-w-screen-xl gap-5">
    <header v-if="!campaignId && !draft" class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 class="text-2xl font-semibold">Campaigns</h1>
        <p class="mt-1 text-ink-gray-6">Manage WhatsApp and SMS simulations, from audience review to delivery.</p>
      </div>
      <Button variant="solid" icon-left="lucide-plus" @click="edit">New campaign</Button>
    </header>

    <Alert v-if="error" :title="error" theme="red" />
    <p v-if="notice" role="status" class="rounded-8 bg-surface-green-2 px-3 py-2 text-sm text-ink-green-3">{{ notice }}</p>

    <form v-if="draft" class="grid gap-5" @submit.prevent="save">
      <header>
        <h1 class="text-2xl font-semibold">{{ campaignId ? 'Edit campaign' : 'New campaign' }}</h1>
        <p v-if="campaign?.state === 'Approved'" class="mt-1 text-ink-gray-6">Saving these changes requires a fresh review before sending.</p>
      </header>
      <fieldset class="grid gap-4 rounded-8 border border-outline-gray-2 p-4 sm:grid-cols-2" :disabled="busy">
        <legend class="px-1 font-semibold">Message</legend>
        <label class="campaign-field sm:col-span-2">Campaign name
          <input v-model.trim="draft.title" required maxlength="140" placeholder="Campus visit reminders" />
        </label>
        <label class="campaign-field sm:col-span-2">Purpose
          <textarea v-model.trim="draft.purpose" required maxlength="500" rows="2" placeholder="Invite the spring intake to a campus visit" />
        </label>
        <label class="campaign-field">Channel
          <select v-model="draft.channel" @change="draft.template = ''"><option v-for="channel in channels" :key="channel">{{ channel }}</option></select>
        </label>
        <label class="campaign-field">Approved template
          <select v-model="draft.template" required>
            <option value="">Select a template</option>
            <option v-for="template in templateOptions" :key="template.name" :value="template.name">{{ template.title }}</option>
          </select>
        </label>
        <p v-if="draftTemplate" class="whitespace-pre-wrap rounded-8 bg-surface-gray-2 p-3 text-sm text-ink-gray-7 sm:col-span-2">{{ draftTemplate.body }}</p>
        <label class="campaign-field">Scheduled send time <span class="font-normal text-ink-gray-6">Optional · {{ boot?.site_timezone || 'site timezone' }}</span>
          <input v-model="draft.scheduled_at" type="datetime-local" />
        </label>
      </fieldset>
      <fieldset class="grid gap-4 rounded-8 border border-outline-gray-2 p-4 sm:grid-cols-2 xl:grid-cols-3" :disabled="busy">
        <legend class="px-1 font-semibold">Audience</legend>
        <template v-if="draft.fixedLeads.length">
          <p class="sm:col-span-2">{{ draft.fixedLeads.length }} leads selected for this campaign.</p>
          <div><Button variant="outline" @click="draft.fixedLeads = []">Use audience filters</Button></div>
        </template>
        <template v-else>
          <label v-for="[key, label] in audienceFields" :key="key" class="campaign-field">{{ label }}
            <select v-model="draft.filters[key]">
              <option value="">Any</option>
              <option v-for="item in selections(key)" :key="item.name" :value="item.name">{{ item.label }}</option>
            </select>
          </label>
          <label class="campaign-field">Last contact from<input v-model="draft.filters.last_contact_from" type="date" /></label>
          <label class="campaign-field">Last contact through<input v-model="draft.filters.last_contact_through" type="date" /></label>
          <label class="campaign-field">Consent eligibility
            <select v-model="draft.filters.consent_eligibility">
              <option value="">All, with exclusion reasons</option>
              <option value="eligible">Eligible only</option>
              <option value="ineligible">Ineligible only</option>
            </select>
          </label>
        </template>
      </fieldset>
      <div class="flex flex-wrap justify-end gap-2">
        <Button variant="outline" :disabled="busy" @click="draft = null">Back</Button>
        <Button type="submit" variant="solid" :loading="busy">Save draft</Button>
      </div>
    </form>

    <template v-else-if="!campaignId">
      <label v-if="rows?.length" class="campaign-field max-w-sm">Find a campaign<input v-model.trim="rowsFilter" type="search" placeholder="Search by name, channel or state" /></label>
      <div v-if="visibleCampaigns.length" class="overflow-auto rounded-8 border border-outline-gray-2">
        <table class="campaign-table">
          <thead><tr><th>Campaign</th><th>State</th><th>Channel</th><th>Eligible</th><th>Excluded</th><th>Scheduled</th></tr></thead>
          <tbody>
            <tr v-for="row in visibleCampaigns" :key="row.name">
              <td><a class="font-medium text-teal-800 hover:underline" :href="'#/campaign/' + encodeURIComponent(row.name)">{{ row.title }}</a><p v-if="row.purpose" class="mt-1 max-w-80 truncate text-ink-gray-6">{{ row.purpose }}</p></td>
              <td><Badge :label="status(row)" :theme="tone(row.state)" /></td><td>{{ row.channel }}</td>
              <td>{{ row.eligible_count }}</td><td>{{ row.excluded_count }}</td><td class="whitespace-nowrap">{{ date(row.scheduled_at, true) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <p v-else class="rounded-8 border border-outline-gray-2 p-8 text-center text-ink-gray-6">{{ rowsFilter ? 'No campaigns match your search.' : 'Create a draft to preview your first campaign.' }}</p>
    </template>

    <template v-else>
      <div class="flex"><Button variant="ghost" icon-left="lucide-arrow-left" @click="emit('open', '')">All campaigns</Button></div>
      <Spinner v-if="loading" class="size-5" />
      <template v-else-if="campaign">
        <header class="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div class="flex flex-wrap items-center gap-2">
              <h1 class="text-2xl font-semibold">{{ campaign.title }}</h1>
              <Badge :label="status(campaign)" :theme="tone(campaign.state)" />
            </div>
            <p v-if="campaign.purpose" class="mt-1 max-w-3xl text-ink-gray-6">{{ campaign.purpose }}</p>
            <p class="mt-2 text-sm text-ink-gray-6">
              {{ campaign.channel }} · {{ detail.template.title }}<span v-if="campaign.scheduled_at"> · {{ date(campaign.scheduled_at, true) }} {{ boot?.site_timezone || '' }}</span>
            </p>
          </div>
          <div class="flex flex-wrap gap-2">
            <Button v-if="canEdit" variant="outline" :disabled="busy" @click="edit">Edit draft</Button>
            <Button v-if="!pendingAction && canEdit" :variant="['Approved', 'Preview'].includes(campaign.state) ? 'outline' : 'solid'" :disabled="busy" @click="action('preview_campaign', 'Audience preview updated.')">
              {{ ['Approved', 'Preview'].includes(campaign.state) ? 'Generate new preview' : 'Preview audience' }}
            </Button>
            <Button v-if="inReview && isMaker && !campaign.review_requested_at && campaign.eligible_count" variant="solid" :disabled="busy" @click="review('request_approval', 'Approval requested.')">Request approval</Button>
            <Button v-if="inReview && !isMaker && campaign.eligible_count" variant="solid" :disabled="busy" @click="review('approve_campaign', campaign.scheduled_at ? 'Campaign approved and scheduled.' : 'Campaign approved.')">Approve campaign</Button>
            <Button v-if="inReview && !isMaker" variant="outline" :disabled="busy" @click="pendingAction = 'reject'">Reject</Button>
            <Button v-if="campaign.state === 'Approved' && !campaign.scheduled_at" variant="solid" :disabled="busy" @click="action('dispatch_campaign', 'Simulation queued.')">Queue simulation</Button>
            <Button v-if="['Approved', 'Queued'].includes(campaign.state) && !campaign.completed_at" theme="red" variant="outline" :disabled="busy" @click="pendingAction = 'stop'">Cancel unsent</Button>
            <Button v-if="showDelivery" variant="outline" icon-left="lucide-refresh-cw" :disabled="busy" @click="load()">Refresh report</Button>
          </div>
        </header>

        <form v-if="pendingAction === 'reject'" class="grid gap-3 rounded-8 border border-outline-gray-2 p-4" @submit.prevent="review('reject_campaign', 'Campaign returned to the author.')">
          <label class="campaign-field">Reason for rejection<textarea v-model.trim="rejectionReason" required maxlength="500" rows="2" /></label>
          <div class="flex gap-2"><Button type="submit" theme="red" variant="solid" :loading="busy">Reject campaign</Button><Button :disabled="busy" @click="pendingAction = ''">Back</Button></div>
        </form>
        <div v-else-if="pendingAction === 'stop'" class="grid gap-3 rounded-8 border border-outline-gray-2 p-4">
          <p>Cancel unsent messages and any scheduled send. Messages already being submitted or sent can still receive delivery updates.</p>
          <div class="flex gap-2"><Button theme="red" variant="solid" :loading="busy" @click="action('stop_campaign', 'Unsent messages cancelled.')">Confirm cancellation</Button><Button :disabled="busy" @click="pendingAction = ''">Back</Button></div>
        </div>
        <Alert v-if="campaign.review_reason" :title="campaign.review_reason" :theme="campaign.state === 'Rejected' ? 'red' : 'orange'" />

        <section v-if="campaign.state !== 'Draft'" aria-label="Campaign snapshot" class="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
          <div class="rounded-8 border border-outline-gray-2 p-4">
            <h2 class="text-lg font-semibold">Audience preview</h2>
            <dl class="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-3">
              <div><dd class="text-xl font-semibold">{{ campaign.eligible_count }}</dd><dt class="text-sm text-ink-gray-6">Eligible</dt></div>
              <div><dd class="text-xl font-semibold">{{ campaign.excluded_count }}</dd><dt class="text-sm text-ink-gray-6">Excluded at preview</dt></div>
              <div><dd class="text-xl font-semibold">{{ currency.format(detail.cost.amount) }}</dd><dt class="text-sm text-ink-gray-6">Estimated simulation cost</dt></div>
            </dl>
            <p class="mt-4 text-sm text-ink-gray-6">{{ detail.cost.units }} {{ campaign.channel === 'SMS' ? 'SMS segments' : 'WhatsApp messages' }} at {{ currency.format(detail.cost.unit_price) }} each. No actual charges.</p>
            <dl v-if="audienceSummary.length" class="mt-4 grid grid-cols-2 gap-x-4 gap-y-2 border-t border-outline-gray-2 pt-3 text-sm">
              <div v-for="[label, value] in audienceSummary" :key="label"><dt class="text-ink-gray-6">{{ label }}</dt><dd class="break-words font-medium">{{ value }}</dd></div>
            </dl>
            <p v-else class="mt-3 text-sm text-ink-gray-6">All enquiries in the previewed audience.</p>
          </div>
          <div class="rounded-8 border border-outline-gray-2 p-4">
            <h2 class="text-lg font-semibold">Message preview</h2>
            <div class="mt-3 grid gap-2 rounded-8 bg-surface-gray-2 p-3">
              <p v-if="detail.template.header_text" class="font-medium">{{ detail.template.header_text }}</p>
              <p class="whitespace-pre-wrap text-sm">{{ previewExample }}</p>
              <p v-if="detail.template.footer_text" class="text-sm text-ink-gray-6">{{ detail.template.footer_text }}</p>
              <p v-if="detail.template.quick_reply_buttons" class="whitespace-pre-wrap border-t border-outline-gray-2 pt-2 text-sm text-teal-800">{{ detail.template.quick_reply_buttons }}</p>
            </div>
          </div>
        </section>

        <section v-if="showDelivery" aria-label="Delivery report" class="grid gap-3 rounded-8 border border-outline-gray-2 p-4">
          <div class="flex flex-wrap items-baseline justify-between gap-2">
            <h2 class="text-lg font-semibold">{{ campaign.channel }} delivery report</h2>
            <p class="text-sm text-ink-gray-6">{{ processed }} of {{ processTotal }} processed</p>
          </div>
          <progress class="campaign-progress" :value="processed" :max="processTotal || 1" aria-label="Campaign processing progress" />
          <dl class="grid grid-cols-3 gap-3 sm:grid-cols-5 lg:grid-cols-10">
            <div v-for="(value, label) in detail.delivery.counts" :key="label" class="rounded-8 bg-surface-gray-2 p-2">
              <dt class="text-xs text-ink-gray-6">{{ label }}</dt><dd class="mt-1 text-lg font-semibold">{{ value }}</dd>
            </div>
          </dl>
        </section>

        <section v-if="detail.snapshot_hash" class="grid gap-3">
          <div class="flex flex-wrap items-end justify-between gap-2">
            <h2 class="text-lg font-semibold">Recipients</h2>
            <label v-if="recipientStates.length" class="campaign-field">Filter by result
              <select v-model="recipientFilter"><option value="">All results</option><option v-for="state in recipientStates" :key="state">{{ state }}</option></select>
            </label>
          </div>
          <div v-if="visibleRecipients.length" class="max-h-[32rem] overflow-auto rounded-8 border border-outline-gray-2">
            <table class="campaign-table">
              <thead><tr><th>Lead</th><th>Result</th><th>Detail</th><th>Personalized message</th></tr></thead>
              <tbody><tr v-for="row in visibleRecipients" :key="row.name">
                <td><a :href="'#/lead/' + encodeURIComponent(row.lead)" class="font-medium text-teal-800 hover:underline">{{ row.lead_name || row.lead }}</a></td>
                <td><Badge :label="row.delivery_state || row.eligibility_state" :theme="tone(row.delivery_state || row.eligibility_state)" /><p v-if="row.delivery_updated_at" class="mt-1 whitespace-nowrap text-xs text-ink-gray-6">{{ date(row.delivery_updated_at, true) }}</p></td>
                <td>{{ row.execution_reason || row.delivery_reason || row.decision_reason }}</td>
                <td class="min-w-52 whitespace-pre-wrap text-sm text-ink-gray-6">{{ row.rendered_message || '—' }}</td>
              </tr></tbody>
            </table>
          </div>
          <p v-else class="rounded-8 bg-surface-gray-2 p-4 text-ink-gray-6">No recipients match the current selection.</p>
        </section>

        <section v-if="detail.history.length" class="grid gap-3">
          <h2 class="text-lg font-semibold">Campaign history</h2>
          <ol class="divide-y divide-outline-gray-2 rounded-8 border border-outline-gray-2">
            <li v-for="(item, index) in detail.history" :key="index" class="grid gap-1 px-3 py-2 sm:grid-cols-[1fr_auto]">
              <div><p class="font-medium">{{ item.action }}</p><p v-if="item.reason && ['Campaign rejected', 'Campaign schedule blocked'].includes(item.action)" class="text-sm text-ink-gray-6">{{ item.reason }}</p></div>
              <p class="text-sm text-ink-gray-6">{{ item.actor }} · {{ date(item.occurred_at, true) }}</p>
            </li>
          </ol>
        </section>
      </template>
    </template>
  </section>
</template>

<style scoped>
.campaign-field {
  display: grid;
  align-content: start;
  gap: .375rem;
  font-size: .875rem;
  font-weight: 500;
}
.campaign-field :is(input, select, textarea) {
  min-width: 0;
  width: 100%;
  border: 1px solid var(--outline-gray-2, #e2e5e3);
  border-radius: .5rem;
  background: var(--surface-gray-1, #fff);
  padding: .45rem .55rem;
  font: inherit;
  font-weight: 400;
}
.campaign-field :is(input, select, textarea):focus-visible {
  outline: 2px solid #127267;
  outline-offset: 1px;
}
.campaign-table {
  width: 100%;
  text-align: left;
  font-size: .875rem;
}
.campaign-table :is(th, td) {
  padding: .65rem .75rem;
  border-bottom: 1px solid var(--outline-gray-2, #e2e5e3);
  vertical-align: top;
}
.campaign-table th {
  background: var(--surface-gray-2, #f5f7f6);
  white-space: nowrap;
}
.campaign-table tr:last-child td {
  border-bottom: 0;
}
.campaign-progress {
  width: 100%;
  height: .5rem;
  accent-color: #127267;
}
</style>
