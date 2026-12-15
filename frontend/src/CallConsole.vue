<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { Alert, Avatar, Badge, Button, Dialog, FormControl, Icon, Select, TabButtons, Textarea } from 'frappe-ui'
import ReferencePanel from './ReferencePanel.vue'
import { call, callDuration, date, plain, tone } from './api'
import { callDrafts } from './leadWorkspace'

const props = defineProps({ lead: Object, initial: Object, blocked: String, outcomes: Array, stages: Array, lostReasons: Array,
  device: String, agent: String, recipient: String, endpoint: String })
const emit = defineEmits(['close', 'changed', 'shared'])
const record = ref(props.initial)
const mobilePane = ref('call')
const knowledgeLead = computed(() => props.lead?.name || record.value?.lead)
const draftKey = props.initial?.id || props.lead?.name
if (!callDrafts.has(draftKey)) callDrafts.set(draftKey, { outcome: '', note: '', followUp: '', stage: '', nextAction: '' })
const draft = callDrafts.get(draftKey)
const error = ref('')
const busy = ref(false)
const now = ref(Date.now())
const linkedEnquiry = ref('')
const identityEvidence = ref('')
const linking = ref(false)
const draftStatus = ref('')
const draftName = computed(() => record.value?.assigned_to_me && !record.value?.outcome ? record.value?.call_log : '')
let draftRevision = null
let lastDraft = ''
let draftTimer
let draftWriting = false
const preConnection = ['Queued', 'Dispatching', 'Accepted', 'Ringing']
const final = ['Completed', 'No Answer', 'Busy', 'Failed']
const canWrap = computed(() => final.includes(record.value?.state) && record.value?.can_wrap && !record.value?.outcome)
const canSave = computed(() => canWrap.value && draft.outcome && (draft.outcome !== 'Callback requested' || draft.followUp)
  && (draft.stage !== 'Not interested' || draft.lostReason))
const active = computed(() => record.value?.state === 'In Progress')
const canControl = computed(() => record.value?.can_control)
const waiting = computed(() => preConnection.includes(record.value?.state))
const incoming = computed(() => record.value?.direction === 'Incoming')
const stateLabel = computed(() => ({ Accepted: 'Initiated', Dispatching: 'Starting call', Ringing: 'Ringing', 'In Progress': 'Connected', Unknown: 'Awaiting reconciliation' }[record.value?.state] || record.value?.state))
const elapsed = computed(() => {
  if (!active.value || !record.value?.connected_at) return record.value?.duration
  const time = record.value.connected_at.replace(' ', 'T').replace(/\.\d+$/, '')
  return Math.max(0, Math.floor((now.value - new Date(time + '+05:30').getTime()) / 1000))
})
let timer
let stopped = false
const key = crypto.randomUUID()

function draftValues(values) {
  const fields = ['outcome', 'note', 'followUp', 'stage', 'nextAction', 'lostReason']
  return Object.fromEntries(fields.map(name => [name, values[name]?.trim() || '']))
}

async function saveDraft() {
  clearTimeout(draftTimer)
  if (!draftName.value || draftRevision == null || draftWriting) return
  const values = draftValues(draft)
  const data = JSON.stringify(values)
  if (data === lastDraft) return
  const name = draftName.value
  draftWriting = true
  draftStatus.value = 'Saving draft…'
  try {
    const result = await call('calls.save_draft', { name, revision: draftRevision, values }, true)
    if (name !== draftName.value) return
    draftRevision = result.revision
    lastDraft = data
    draftStatus.value = 'Draft saved'
  } catch (err) {
    draftStatus.value = err.message
    return
  } finally {
    draftWriting = false
  }
  if (!stopped && JSON.stringify(draftValues(draft)) !== lastDraft) saveDraft()
}

watch(draftName, async (name) => {
  draftRevision = null
  if (!name) return
  try {
    const result = await call('calls.draft', { name })
    if (stopped || draftName.value !== name) return
    const saved = draftValues(result.values)
    const current = draftValues(draft)
    if (!Object.values(current).some(Boolean)) Object.assign(draft, saved)
    lastDraft = JSON.stringify(saved)
    draftRevision = result.revision
    if (Object.values(saved).some(Boolean)) draftStatus.value = 'Draft saved'
    if (JSON.stringify(draftValues(draft)) !== lastDraft) saveDraft()
  } catch (err) { draftStatus.value = err.message }
}, { immediate: true })

watch(draft, () => {
  clearTimeout(draftTimer)
  draftTimer = setTimeout(saveDraft, 600)
})

async function refresh(intent, retries = 0) {
  clearTimeout(timer)
  const result = await call('calls.status', { intent })
  if (stopped) return
  record.value = result
  if (waiting.value && !retries) emit('changed')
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
  const result = await call('send_message', {
    lead: props.lead.name, channel: 'Voice', operation: 'Call', idempotency_key: key, scenario: 'Connected',
    expected_endpoint: props.endpoint,
  }, true)
  record.value = { intent: result.name, state: result.state, lead: props.lead.name }
  callDrafts.set(result.name, draft)
  callDrafts.delete(draftKey)
  emit('changed')
  await refresh(result.name)
})
const end = perform(async () => {
  if (incoming.value) {
    record.value = await call('calls.inbound_action', { name: record.value.call_log, action: 'End' }, true)
    emit('changed')
    return
  }
  await call('calls.end', { intent: record.value.intent }, true)
  await refresh(record.value.intent)
})
const sync = perform(async () => {
  await refresh(record.value.intent)
})
const cancel = perform(async () => {
  await call('cancel_intent', { name: record.value.intent }, true)
  await refresh(record.value.intent)
})
const inbound = action => perform(async () => {
  record.value = await call('calls.inbound_action', { name: record.value.call_log, action }, true)
  emit('changed')
})()
const linkIntake = perform(async () => {
  record.value = await call('calls.link_intake', {
    name: record.value.call_log, lead: linkedEnquiry.value.trim(), evidence: identityEvidence.value,
  }, true)
  linking.value = false
  emit('changed', 'Enquiry linked to call')
})
const save = perform(async () => {
  if (!canSave.value) return
  await call('calls.wrap_up', {
    name: record.value.call_log, outcome: draft.outcome, note: draft.note,
    follow_up: draft.followUp ? draft.followUp.replace('T', ' ') : null,
    stage: draft.stage || null, next_action: draft.nextAction,
    lost_reason: draft.stage === 'Not interested' ? draft.lostReason : null,
  }, true)
  draftRevision = null
  callDrafts.delete(record.value.id || draftKey)
  emit('changed', 'Call summary saved')
  emit('close')
})

onMounted(() => {
  if (waiting.value && record.value?.intent) sync()
})
const clock = setInterval(() => now.value = Date.now(), 1000)
onUnmounted(() => {
  stopped = true
  saveDraft()
  clearTimeout(timer)
  clearInterval(clock)
})
</script>

<template>
  <Dialog :open="true" :size="knowledgeLead ? '6xl' : '3xl'" :title="incoming && waiting ? 'Incoming call' : record ? 'Call details' : 'Start a call'" :dismissible="!busy" :show-close-button="!busy" @update:open="open => !open && emit('close')">
    <div class="grid gap-3">
      <div class="call-banner">
        <Avatar :label="lead?.lead_name || record?.lead_name" size="lg" />
        <div class="min-w-0 flex-1">
          <div class="text-lg font-semibold">{{ lead?.lead_name || record?.lead_name }}</div>
          <div class="mt-1 text-sm">{{ record?.recipient || recipient || record?.route }}<span v-if="lead?.uc_programme"> · {{ lead.uc_programme }}</span></div>
        </div>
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
          <dl class="dock-details">
            <div><dt>Agent</dt><dd>{{ record?.agent || agent || 'Admissions desk' }}</dd></div>
            <div><dt>{{ incoming ? 'Caller' : 'Recipient' }}</dt><dd>{{ record?.recipient || recipient || '—' }}</dd></div>
            <div><dt>Calling device</dt><dd>{{ record?.device || device || 'Simulated phone' }}</dd></div>
            <div v-if="record?.provider_id"><dt>Provider SID</dt><dd>{{ record.provider_id }}</dd></div>
          </dl>
          <template v-if="!record">
            <Alert v-if="blocked" :title="blocked" theme="amber" />
          </template>
          <template v-else>
            <div class="flex flex-wrap items-center gap-2" aria-live="polite">
              <Badge :label="stateLabel" :theme="tone(record.state)" />
              <span v-if="active || elapsed != null" class="font-medium tabular-nums">{{ callDuration(elapsed) }}</span>
            </div>
            <p v-if="record.route" class="text-sm text-ink-gray-6">{{ record.route }}</p>
            <div v-if="incoming && canControl && !record.lead && !record.outcome && (active || record.state === 'Completed')" class="grid gap-2">
              <Button type="button" variant="outline" icon-left="lucide-link-2" :aria-expanded="linking" @click="linking = !linking">Link existing enquiry</Button>
              <template v-if="linking">
                <FormControl v-model="linkedEnquiry" label="Enquiry ID" maxlength="140" />
                <FormControl v-model="identityEvidence" label="How did you confirm the caller’s identity?" maxlength="500" />
                <Button type="button" variant="solid" :loading="busy" :disabled="!linkedEnquiry.trim() || !identityEvidence.trim()" @click="linkIntake">Confirm link</Button>
              </template>
            </div>
            <p v-if="record.reason && ['Unknown', 'Failed', 'Suppressed', 'Cancelled'].includes(record.state)" class="text-sm text-ink-gray-6">{{ record.reason }}</p>
            <Button v-if="active && canControl" theme="red" variant="solid" icon-left="lucide-phone-off" :loading="busy" @click="end">End call</Button>
            <div v-if="incoming && waiting && canControl" class="flex flex-wrap gap-2">
              <Button variant="solid" icon-left="lucide-phone" :loading="busy" @click="inbound('Answer')">Answer call</Button>
              <Button variant="outline" :disabled="busy" @click="inbound('Miss')">Mark missed</Button>
            </div>
            <Button v-else-if="waiting && record.intent" variant="outline" icon-left="lucide-refresh-cw" :loading="busy" @click="sync">Refresh status</Button>
            <Button v-if="record.state === 'Queued'" variant="outline" :disabled="busy" @click="cancel">Cancel queued call</Button>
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
          <template v-else-if="!record || canWrap || (canControl && (active || waiting || record.state === 'Unknown'))">
            <p v-if="draftStatus" class="text-xs text-ink-gray-6" role="status">{{ draftStatus }}</p>
            <label class="grid gap-2 text-sm font-medium">Counselling notes
              <Textarea v-model="draft.note" :rows="4" maxlength="1700" placeholder="Questions, advice and agreed next steps" />
            </label>
            <label class="grid gap-2 text-sm font-medium">Outcome
              <Select v-model="draft.outcome" :options="[{ label: 'Choose an outcome', value: '' }, ...outcomes]" />
            </label>
            <FormControl v-model="draft.followUp" label="Follow-up time (IST)" type="datetime" />
            <label v-if="knowledgeLead" class="grid gap-2 text-sm font-medium">Update admission stage
              <Select v-model="draft.stage" :options="[{ label: 'Keep current stage', value: '' }, ...stages]" />
            </label>
            <label v-if="draft.stage === 'Not interested'" class="grid gap-2 text-sm font-medium">Closed enquiry reason
              <Select v-model="draft.lostReason" :options="lostReasons" />
            </label>
            <FormControl v-if="knowledgeLead" v-model="draft.nextAction" label="Next action" maxlength="160" />
          </template>
          <p v-else class="text-sm text-ink-gray-6">The call’s assigned counsellor can save its summary after the call ends.</p>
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
      <div class="flex flex-wrap justify-end gap-3">
        <Button variant="outline" :disabled="busy" @click="emit('close')">{{ active || waiting || record?.state === 'Unknown' ? 'Minimize' : 'Close' }}</Button>
        <Button v-if="!record" variant="solid" type="submit" form="call-console-form" :disabled="!!blocked" :loading="busy" icon-left="lucide-phone">Start call</Button>
        <Button v-else-if="canWrap" variant="solid" type="submit" form="call-console-form" :disabled="!canSave" :loading="busy">Save call summary</Button>
      </div>
    </template>
  </Dialog>
</template>
