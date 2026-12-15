<script setup>
import { computed, ref, watch } from 'vue'
import { Alert, Badge, Button, Dialog, FormControl, Select, Spinner, Tabs, TabList, TabPanel, TabTrigger } from 'frappe-ui'
import { call, date, tone } from './api'

const props = defineProps({ data: Object, templates: Array })
const emit = defineEmits(['toggle', 'refresh'])
const tab = ref('health')
const requests = ref(null)
const offset = ref(0)
const issues = ref(false)
const lifecycle = ref(null)
const inspectorOpen = ref(false)
const receipt = ref('')
const sentReceipts = new Set()
const busy = ref(false)
const error = ref('')
const notice = ref('')
const scenario = ref('reply')
const lead = ref('')
const message = ref('Could you share the programme brochure?')
const template = ref('')
const response = ref('')
const scenarioTypes = [
  { value: 'reply', label: 'WhatsApp applicant reply' },
  { value: 'inbound', label: 'Incoming call' },
  { value: 'unknown', label: 'Incoming call from an unknown number' },
  { value: 'WhatsApp', label: 'WhatsApp template' },
  { value: 'SMS', label: 'SMS template' },
  { value: 'Voice', label: 'Outbound call' },
]
const results = computed(() => ({
  inbound: ['Ringing', 'Connected', 'Missed'],
  unknown: ['Ringing', 'Connected', 'Missed'],
  Voice: ['Connected', 'Busy', 'No Answer', 'Rejected', 'Timeout', 'Delayed', 'Rate Limited'],
  WhatsApp: ['Success', 'Rejected', 'Timeout', 'Delayed', 'Rate Limited'],
  SMS: ['Success', 'Rejected', 'Timeout', 'Delayed', 'Rate Limited'],
}[scenario.value] || []))
const templateOptions = computed(() => props.templates.filter(row => row.channel === scenario.value)
  .map(row => ({ label: row.title, value: row.name })))
const receiptOptions = computed(() => {
  const item = lifecycle.value
  if (!item) return []
  if (!item.provider_object_id) return item.state === 'Unknown' ? [item.channel === 'Voice' ? 'Completed' : 'Delivered', 'Failed'] : []
  return { WhatsApp: ['Sent', 'Delivered', 'Read', 'Failed'], SMS: ['Delivered', 'Failed'],
    Voice: ['Ringing', 'In Progress', 'Completed', 'Busy', 'No Answer', 'Failed'] }[item.channel] || []
})

async function perform(handler) {
  if (busy.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try { await handler() }
  catch (err) { error.value = err.message }
  finally { busy.value = false }
}

async function loadRequests(start = 0) {
  requests.value = await call('diagnostics.requests', { offset: start, issue_only: Number(issues.value) })
  offset.value = start
}

function refresh() {
  emit('refresh')
  if (tab.value === 'requests') perform(() => loadRequests(offset.value))
}

watch([tab, issues], () => {
  if (tab.value === 'requests') perform(() => loadRequests())
})
watch(scenario, () => { template.value = ''; response.value = results.value[0] || '' })

function inspect(name) {
  perform(async () => {
    lifecycle.value = await call('diagnostics.lifecycle', { name })
    receipt.value = receiptOptions.value[0] || ''
    inspectorOpen.value = true
  })
}

function selectLead(name) {
  lead.value = name
  inspectorOpen.value = false
  tab.value = 'scenarios'
}

function sendReceipt(replay) {
  perform(async () => {
    const name = lifecycle.value.name
    const args = { name, status: receipt.value }
    const fixture = `diagnostics:${name}:${receipt.value}`
    if (lifecycle.value.provider_object_id && (!replay || sentReceipts.has(fixture))) args.event_key = fixture
    const result = await call('simulate_receipt', args, true)
    if (args.event_key) sentReceipts.add(fixture)
    lifecycle.value = await call('diagnostics.lifecycle', { name })
    await loadRequests(offset.value)
    emit('refresh')
    notice.value = result.duplicate ? 'Duplicate receipt ignored.' : `Request status is ${result.state}.`
  })
}

function runScenario() {
  perform(async () => {
    const applicant = lead.value.trim()
    const key = crypto.randomUUID()
    if (scenario.value === 'reply') {
      await call('simulate_incoming', { lead: applicant, content: message.value, event_key: key }, true)
      notice.value = 'Applicant reply received.'
    } else if (['inbound', 'unknown'].includes(scenario.value)) {
      let phone = '+910000000042'
      if (scenario.value === 'inbound') {
        const data = await call('lead_detail', { name: applicant })
        phone = data.endpoints.find(item => item.channel === 'Voice' && item.mapping_status === 'Verified')?.phone_e164
      }
      if (!phone) throw new Error('Verify the applicant’s voice recipient first.')
      const result = await call('calls.simulate_inbound', { phone, scenario: response.value, event_key: key }, true)
      notice.value = `Incoming call · ${result.state} · ${result.agent || result.route}`
    } else {
      const voice = scenario.value === 'Voice'
      const args = { lead: applicant, channel: scenario.value, scenario: response.value, idempotency_key: key,
        operation: voice ? 'Call' : 'Template' }
      if (!voice) args.template = template.value
      const result = await call('send_message', args, true)
      notice.value = `Request queued. Correlation ID ${result.name}.`
    }
    emit('refresh')
  })
}
</script>

<template>
  <div class="mx-auto flex max-w-screen-xl flex-col gap-5">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-semibold">Integration diagnostics</h1>
      <Button variant="outline" icon-left="lucide-refresh-cw" :disabled="busy" @click="refresh">Refresh</Button>
    </header>

    <Alert v-if="error && !inspectorOpen" :title="error" theme="red" role="alert" />
    <Alert v-if="notice && !inspectorOpen" :title="notice" theme="green" role="status" />

    <Tabs v-model="tab">
      <TabList>
        <TabTrigger value="health" label="Provider health" />
        <TabTrigger value="requests" label="Lifecycle" />
        <TabTrigger v-if="data.demo" value="scenarios" label="Demo scenarios" />
      </TabList>
      <TabPanel value="health" class="grid gap-4 pt-4">
        <div class="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
          <span>Short queue workers <Badge :label="data.short_workers == null ? 'Unavailable' : String(data.short_workers)" :theme="data.short_workers ? 'green' : 'amber'" /></span>
          <span>Scheduler <Badge :label="data.scheduler" :theme="data.scheduler === 'Recent sweep' ? 'green' : 'amber'" /></span>
          <span class="text-ink-gray-6">Last outbox sweep {{ date(data.last_sweep, true) }}</span>
        </div>
        <div class="grid gap-4 lg:grid-cols-3">
          <section v-for="item in data.accounts" :key="item.name" class="min-w-0 rounded-8 border border-outline-gray-2 p-4">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <h2 class="text-lg font-semibold">{{ item.title }}</h2>
              <Badge :label="item.connection" :theme="tone(item.connection)" />
            </div>
            <p class="mt-2 text-sm text-ink-gray-7">{{ item.capabilities }}</p>
            <div class="my-4 grid grid-cols-2 gap-2 border-y border-outline-gray-2 py-3 sm:grid-cols-4">
              <div v-for="[label, count] in [['Queued', item.queued], ['Pending', item.pending], ['Failed', item.failed], ['Unknown', item.unknown]]" :key="label">
                <div class="text-xl font-semibold">{{ count }}</div>
                <div class="text-sm text-ink-gray-6">{{ label }}</div>
              </div>
            </div>
            <dl class="grid gap-2 text-sm">
              <div><dt class="text-ink-gray-6">Mock origin</dt><dd class="break-all font-mono">{{ item.endpoint || 'Unavailable' }}</dd></div>
              <div><dt class="text-ink-gray-6">Account</dt><dd>{{ item.provider }} · {{ item.sender_identity || '—' }}</dd></div>
              <div><dt class="text-ink-gray-6">Oldest queued</dt><dd>{{ date(item.oldest_queued, true) }}</dd></div>
              <div><dt class="text-ink-gray-6">Last accepted request</dt><dd>{{ date(item.last_accepted, true) }}</dd></div>
              <div><dt class="text-ink-gray-6">Last callback or reply</dt><dd>{{ date(item.last_callback, true) }}</dd></div>
            </dl>
            <Button class="mt-4" variant="outline" :disabled="busy || !data.demo" @click="emit('toggle', item)">{{ item.enabled ? 'Pause' : 'Enable' }}</Button>
          </section>
        </div>
      </TabPanel>

      <TabPanel value="requests" class="grid gap-3 pt-4">
        <Button class="w-fit" :variant="issues ? 'solid' : 'outline'" :aria-pressed="issues" :disabled="busy" @click="issues = !issues">Issues only</Button>
        <Spinner v-if="busy && !requests" class="size-5" />
        <p v-else-if="!requests?.items.length" class="text-sm text-ink-gray-6">No requests to show.</p>
        <div v-else class="divide-y divide-outline-gray-2 rounded-8 border border-outline-gray-2">
          <div v-for="row in requests.items" :key="row.name" class="flex flex-wrap items-center justify-between gap-3 p-3">
            <div>
              <p class="text-sm font-medium">{{ row.channel }} · {{ row.operation }} <Badge :label="row.state" :theme="tone(row.state)" /></p>
              <p class="mt-1 text-xs text-ink-gray-6">{{ row.name }} · Queued {{ date(row.creation, true) }} · Callback {{ date(row.last_callback, true) }}</p>
            </div>
            <Button variant="outline" size="sm" :disabled="busy" @click="inspect(row.name)">Inspect request</Button>
          </div>
        </div>
        <div v-if="offset || requests?.has_more" class="flex gap-2">
          <Button variant="outline" :disabled="busy || !offset" @click="perform(() => loadRequests(offset - 20))">Previous</Button>
          <Button variant="outline" :disabled="busy || !requests?.has_more" @click="perform(() => loadRequests(offset + 20))">Next</Button>
        </div>
      </TabPanel>

      <TabPanel v-if="data.demo" value="scenarios" class="pt-4">
        <form class="grid max-w-xl gap-4" @submit.prevent="runScenario">
          <label class="grid gap-1.5 text-sm font-medium">Scenario<Select v-model="scenario" :options="scenarioTypes" /></label>
          <FormControl v-if="scenario !== 'unknown'" v-model="lead" label="Enquiry ID" description="Copy the ID from the enquiry URL or pick Use enquiry in the lifecycle inspector." required />
          <FormControl v-if="scenario === 'reply'" v-model="message" type="textarea" label="Applicant message" :maxlength="2000" required />
          <label v-if="results.length" class="grid gap-1.5 text-sm font-medium">Simulated result<Select v-model="response" :options="results" /></label>
          <label v-if="templateOptions.length" class="grid gap-1.5 text-sm font-medium">Approved template
            <Select v-model="template" :options="[{ label: 'Choose a template', value: '' }, ...templateOptions]" />
          </label>
          <Button class="w-fit" variant="solid" type="submit" :loading="busy" :disabled="(scenario !== 'unknown' && !lead.trim()) || (templateOptions.length > 0 && !template)">Run scenario</Button>
        </form>
      </TabPanel>
    </Tabs>

    <Dialog v-model:open="inspectorOpen" title="Communication lifecycle" size="lg">
      <template #body-content>
        <div v-if="lifecycle" class="grid gap-4 text-sm">
          <Alert v-if="error" :title="error" theme="red" role="alert" />
          <Alert v-if="notice" :title="notice" theme="green" role="status" />
          <div>
            <p class="font-medium">{{ lifecycle.channel }} · {{ lifecycle.operation }} <Badge :label="lifecycle.state" :theme="tone(lifecycle.state)" /></p>
            <p class="mt-1 break-all text-ink-gray-6">Correlation ID {{ lifecycle.name }} · {{ date(lifecycle.creation, true) }}</p>
            <p v-if="lifecycle.reason" class="mt-1">{{ lifecycle.reason }}</p>
          </div>
          <section class="grid gap-2">
            <h3 class="font-semibold">Dispatch attempts</h3>
            <p v-if="!lifecycle.attempts.length" class="text-ink-gray-6">No dispatch attempt recorded.</p>
            <p v-for="item in lifecycle.attempts" :key="item.attempt_number" class="break-all">
              Attempt {{ item.attempt_number }} · {{ date(item.started_at, true) }} <Badge :label="item.outcome" :theme="tone(item.outcome)" />
              <span v-if="item.provider_object_id" class="block text-xs text-ink-gray-6">{{ item.provider_object_id }}</span>
            </p>
          </section>
          <section class="grid gap-2">
            <h3 class="font-semibold">Callbacks and reconciliation</h3>
            <p v-if="!lifecycle.events.length" class="text-ink-gray-6">No callback or reconciliation recorded.</p>
            <p v-for="(item, index) in lifecycle.events" :key="index">
              {{ item.event_type }} · {{ date(item.occurred_at, true) }} <Badge :label="item.normalized_status" :theme="tone(item.normalized_status)" />
            </p>
          </section>
          <div v-if="data.demo && receiptOptions.length" class="flex flex-wrap items-end gap-2">
            <label class="grid gap-1.5 text-sm font-medium">Result<Select v-model="receipt" :options="receiptOptions" /></label>
            <Button variant="outline" :loading="busy" @click="sendReceipt(false)">{{ lifecycle.provider_object_id ? 'Send callback' : 'Reconcile' }}</Button>
            <Button v-if="lifecycle.provider_object_id" variant="ghost" :disabled="busy" @click="sendReceipt(true)">Replay provider event</Button>
          </div>
        </div>
      </template>
      <template #actions>
        <Button v-if="data.demo && lifecycle" variant="outline" @click="selectLead(lifecycle.lead)">Use enquiry</Button>
        <Button variant="solid" @click="inspectorOpen = false">Close</Button>
      </template>
    </Dialog>
  </div>
</template>
