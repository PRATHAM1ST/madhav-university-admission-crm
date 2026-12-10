<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Alert, Avatar, Badge, Button, Dialog, FormControl, Icon, Select, TabButtons, Textarea } from 'frappe-ui'
import ReferencePanel from './ReferencePanel.vue'
import { call, callDuration, date, plain, tone } from './api'

const props = defineProps({ lead: Object, initial: Object, blocked: String, outcomes: Array })
const emit = defineEmits(['close', 'changed', 'shared'])
const record = ref(props.initial)
const mobilePane = ref('call')
const knowledgeLead = computed(() => props.lead?.name || props.initial?.lead)
const scenario = ref('Connected')
const outcome = ref('')
const note = ref('')
const followUp = ref('')
const error = ref('')
const busy = ref(false)
const now = ref(Date.now())
const options = [
  { value: 'Connected', label: 'Applicant answers' },
  { value: 'No Answer', label: 'Applicant does not answer' },
  { value: 'Busy', label: 'Applicant is busy' },
  { value: 'Rejected', label: 'Provider rejects the call' },
  { value: 'Timeout', label: 'Provider times out' },
]
const preConnection = ['Queued', 'Dispatching', 'Accepted', 'Ringing']
const final = ['Completed', 'No Answer', 'Busy', 'Failed']
const canWrap = computed(() => final.includes(record.value?.state) && !!record.value?.call_log && !!record.value?.lead && !record.value?.outcome)
const canSave = computed(() => canWrap.value && outcome.value && (outcome.value !== 'Callback requested' || followUp.value))
const dirty = computed(() => !record.value?.outcome && !!(note.value.trim() || followUp.value || outcome.value))
const active = computed(() => record.value?.state === 'In Progress')
const waiting = computed(() => preConnection.includes(record.value?.state))
const elapsed = computed(() => {
  if (!active.value || !record.value?.connected_at) return record.value?.duration
  const time = record.value.connected_at.replace(' ', 'T').replace(/\.\d+$/, '')
  return Math.max(0, Math.floor((now.value - new Date(time + '+05:30').getTime()) / 1000))
})
let timer
let stopped = false
let key = crypto.randomUUID()
let submittedScenario

async function refresh(intent, retries = 0) {
  clearTimeout(timer)
  const result = await call('calls.status', { intent })
  if (stopped) return
  record.value = result
  if (waiting.value && retries < 20) {
    timer = setTimeout(() => refresh(intent, retries + 1).catch(err => { error.value = err.message }), 900)
  } else {
    emit('changed')
  }
}

function perform(handler) {
  return async () => {
    if (busy.value) return
    busy.value = true
    error.value = ''
    try { await handler() }
    catch (err) { error.value = err.message }
    finally { busy.value = false }
  }
}

const start = perform(async () => {
  if (props.blocked || record.value) return
  if (submittedScenario && submittedScenario !== scenario.value) key = crypto.randomUUID()
  submittedScenario = scenario.value
  const result = await call('send_message', {
    lead: props.lead.name, channel: 'Voice', operation: 'Call', idempotency_key: key, scenario: scenario.value,
  }, true)
  record.value = { intent: result.name, state: result.state, lead: props.lead.name }
  await refresh(result.name)
})
const end = perform(async () => {
  await call('calls.end', { intent: record.value.intent }, true)
  await refresh(record.value.intent)
})
const sync = perform(async () => {
  await refresh(record.value.intent)
})
const resolve = status => perform(async () => {
  await call('simulate_receipt', { name: record.value.intent, status }, true)
  await refresh(record.value.intent)
})()
const save = perform(async () => {
  if (!canSave.value) return
  await call('calls.wrap_up', {
    name: record.value.call_log, outcome: outcome.value, note: note.value,
    follow_up: followUp.value ? followUp.value.replace('T', ' ') : null,
  }, true)
  emit('changed', 'Call summary saved')
  emit('close')
})

onMounted(() => {
  if (waiting.value && record.value?.intent) sync()
})
const clock = setInterval(() => now.value = Date.now(), 1000)
onUnmounted(() => {
  stopped = true
  clearTimeout(timer)
  clearInterval(clock)
})
</script>

<template>
  <Dialog :open="true" :size="knowledgeLead ? '6xl' : '3xl'" :title="record ? 'Call details' : 'Start a call simulation'" :dismissible="!busy && !dirty" :show-close-button="!busy && !dirty" @update:open="open => !open && emit('close')">
    <div class="grid gap-3">
      <div class="call-banner">
        <Avatar :label="lead?.lead_name || record?.lead_name" size="lg" />
        <div class="min-w-0 flex-1">
          <div class="text-lg font-semibold">{{ lead?.lead_name || record?.lead_name }}</div>
          <div class="mt-1 text-sm">{{ lead?.mobile_no || record?.agent || record?.route }}<span v-if="lead?.uc_programme"> · {{ lead.uc_programme }}</span></div>
        </div>
        <Badge label="Simulation" theme="amber" />
      </div>
      <Alert v-if="error" :title="error" theme="red" role="alert" />
      <div v-if="knowledgeLead" class="lg:hidden">
        <TabButtons v-model="mobilePane" :options="[{ label: 'Call', value: 'call' }, { label: 'Reference', value: 'reference' }]" />
      </div>
      <div class="call-reference-layout" :class="{ 'with-reference': knowledgeLead }">
      <div class="call-reference-scroll" :class="{ 'hidden lg:block': mobilePane === 'reference' }">
      <form id="call-console-form" @submit.prevent="record ? save() : start()">
      <div class="grid gap-4 sm:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <section class="grid content-start gap-3 rounded-8 border border-outline-gray-2 p-4" aria-label="Call status">
          <div class="flex items-start gap-2">
            <Icon name="lucide-phone" class="mt-0.5 size-4 shrink-0" />
            <h2 class="font-semibold">{{ record?.direction || 'Outgoing' }} call</h2>
          </div>
          <template v-if="!record">
            <label class="grid gap-2 text-sm font-medium">Simulated response<Select v-model="scenario" :options="options" /></label>
            <Alert v-if="blocked" :title="blocked" theme="amber" />
          </template>
          <template v-else>
            <div class="flex flex-wrap items-center gap-2" aria-live="polite">
              <Badge :label="active ? 'Connected' : record.state" :theme="tone(record.state)" />
              <span v-if="active || elapsed != null" class="font-medium tabular-nums">{{ callDuration(elapsed) }}</span>
            </div>
            <p v-if="record.route" class="text-sm text-ink-gray-6">{{ record.route }}</p>
            <p v-if="record.reason && ['Unknown', 'Failed', 'Suppressed', 'Cancelled'].includes(record.state)" class="text-sm text-ink-gray-6">{{ record.reason }}</p>
            <Button v-if="active" theme="red" variant="solid" icon-left="lucide-phone-off" :loading="busy" @click="end">End simulation</Button>
            <Button v-if="waiting" variant="outline" icon-left="lucide-refresh-cw" :loading="busy" @click="sync">Refresh status</Button>
            <div v-if="record.state === 'Unknown'" class="grid gap-2">
              <span class="text-sm font-medium">Resolve the original request</span>
              <div class="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" :disabled="busy" @click="resolve('Completed')">Completed</Button>
                <Button size="sm" variant="outline" :disabled="busy" @click="resolve('Failed')">Failed</Button>
              </div>
            </div>
            <div class="grid gap-2 border-t border-outline-gray-1 pt-3">
              <h3 class="flex items-center gap-2 font-medium"><Icon name="lucide-headphones" class="size-4" />Recording</h3>
              <template v-if="record.recording === 'Ready'">
                <p class="text-sm text-ink-gray-6">Synthetic playback sample</p>
                <audio class="w-full max-w-full" controls preload="none" :src="`/api/method/university_communications.calls.recording?name=${encodeURIComponent(record.call_log)}`" />
              </template>
              <p v-else class="text-sm text-ink-gray-6">{{ record.recording === 'Pending' ? 'Sample available when the call ends.' : 'No playback sample for this call.' }}</p>
            </div>
          </template>
        </section>
        <section class="grid content-start gap-3 rounded-8 border border-outline-gray-2 p-4" aria-label="Call notes and follow-up">
          <h2 class="flex items-center gap-2 font-semibold"><Icon name="lucide-clipboard-pen-line" class="size-4" />Call notes</h2>
          <template v-if="record?.outcome">
            <Badge :label="record.outcome" theme="green" class="w-fit" />
            <p v-if="record.note" class="whitespace-pre-wrap break-words text-sm">{{ plain(record.note) }}</p>
            <p v-if="record.follow_up" class="text-sm text-ink-gray-6">Follow-up {{ date(record.follow_up, true) }} IST</p>
          </template>
          <template v-else-if="!record || (record.lead && (active || waiting || canWrap || record.state === 'Unknown'))">
            <label class="grid gap-2 text-sm font-medium">Counselling notes
              <Textarea v-model="note" :rows="4" maxlength="1700" placeholder="Questions, advice and agreed next steps" />
            </label>
            <label class="grid gap-2 text-sm font-medium">Outcome
              <Select v-model="outcome" :options="[{ label: 'Choose an outcome', value: '' }, ...outcomes]" />
            </label>
            <FormControl v-model="followUp" label="Follow-up time (IST)" type="datetime-local" />
          </template>
          <p v-else class="text-sm text-ink-gray-6">{{ record.lead ? 'Notes are available when this call has a final status and a call log.' : 'Counselling notes require a linked enquiry.' }}</p>
        </section>
      </div>
      </form>
      </div>
      <div v-if="knowledgeLead" class="call-reference-scroll" :class="{ 'hidden lg:block': mobilePane !== 'reference' }">
        <ReferencePanel :lead-id="knowledgeLead" compact @queued="emit('shared', knowledgeLead)" />
      </div>
      </div>
    </div>
    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button variant="outline" :disabled="busy" @click="emit('close')">{{ dirty ? 'Discard draft and close' : 'Close' }}</Button>
        <Button v-if="!record" variant="solid" type="submit" form="call-console-form" :disabled="!!blocked" :loading="busy" icon-left="lucide-phone">Start simulation</Button>
        <Button v-else-if="canWrap" variant="solid" type="submit" form="call-console-form" :disabled="!canSave" :loading="busy">Save call summary</Button>
      </div>
    </template>
  </Dialog>
</template>
