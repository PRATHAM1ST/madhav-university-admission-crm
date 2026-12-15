<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { Alert, Badge, Button, Icon } from 'frappe-ui'
import { call, callDuration, tone } from './api'

const props = defineProps({ snapshot: Object, manager: Boolean })
const emit = defineEmits(['open', 'changed'])
const expanded = ref(false)
const now = ref(Date.now())
const busy = ref('')
const problem = ref('')
const active = computed(() => props.snapshot?.active || [])
const waiting = computed(() => props.snapshot?.waiting || [])
const wrapUp = computed(() => props.snapshot?.wrap_up || [])
const ringing = computed(() => active.value.find(row => row.direction === 'Incoming' && row.state === 'Ringing'))
const connected = computed(() => active.value.find(row => row.state === 'In Progress'))
const announcement = computed(() => ringing.value ? `Incoming call for ${ringing.value.lead_name}` : '')

function secondsSince(value) {
  if (!value) return null
  const parsed = new Date(value.replace(' ', 'T').replace(/\.\d+$/, '') + '+05:30').getTime()
  return Math.max(0, (now.value - parsed) / 1000)
}

function stateLabel(record) {
  return { 'In Progress': 'Connected', Accepted: 'Starting call', Unknown: 'Awaiting reconciliation' }[record.state] || record.state
}

async function command(method, args, id) {
  if (busy.value) return
  problem.value = ''
  busy.value = id
  try { await call(method, args, true) }
  catch (error) { problem.value = error.message }
  finally { emit('changed'); busy.value = '' }
}

function inbound(record, action) {
  return command('calls.inbound_action', { name: record.call_log, action }, record.id)
}

function end(record) {
  if (record.direction === 'Incoming') return inbound(record, 'End')
  return command('calls.end', { intent: record.intent }, record.id)
}

let clock
watch(expanded, (open) => {
  clearInterval(clock)
  if (open) {
    now.value = Date.now()
    clock = setInterval(() => { now.value = Date.now() }, 1000)
  }
})
onUnmounted(() => clearInterval(clock))
</script>

<template>
  <Button variant="ghost" size="sm" icon-left="lucide-phone" :aria-expanded="expanded" aria-controls="workspace-call-center" @click="expanded = !expanded">
    Call Center
    <span v-if="waiting.length || wrapUp.length" class="ml-1 text-xs tabular-nums">{{ waiting.length + wrapUp.length }}</span>
  </Button>
  <Teleport to="body">
    <div class="pointer-events-none fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-40 ml-auto grid w-auto max-w-[26rem] justify-items-end gap-2 sm:right-5 sm:left-auto sm:w-[26rem]">
      <span class="sr-only" aria-live="polite">{{ announcement }}</span>
      <div v-if="!expanded && (ringing || connected)" class="pointer-events-auto flex w-full items-center justify-between gap-3 rounded-8 border border-outline-gray-2 bg-surface-base p-2.5 shadow-lg">
        <Button variant="ghost" icon-left="lucide-phone-incoming" class="min-w-0" @click="expanded = true">
          <span class="truncate">{{ ringing ? 'Incoming call' : 'Connected' }} · {{ (ringing || connected).lead_name }}</span>
        </Button>
        <Button v-if="ringing" variant="solid" :loading="busy === ringing.id" @click="expanded = true; inbound(ringing, 'Answer')">Answer</Button>
      </div>
      <aside v-show="expanded" id="workspace-call-center" aria-label="Call Center" class="pointer-events-auto w-full overflow-hidden rounded-12 border border-outline-gray-2 bg-surface-base shadow-xl">
        <header class="flex items-center gap-2 border-b border-outline-gray-2 px-3 py-2.5">
          <Icon name="lucide-phone" class="size-4 text-ink-gray-6" />
          <h2 class="mr-auto text-base font-semibold">Call Center</h2>
          <Badge label="Simulation" theme="amber" />
          <Button icon="lucide-minus" size="sm" variant="ghost" aria-label="Minimize Call Center" @click="expanded = false" />
        </header>
        <div class="grid max-h-[min(62dvh,32rem)] gap-4 overflow-y-auto px-3 py-3">
          <Alert v-if="problem" :title="problem" theme="red" role="alert" />
          <p v-if="!snapshot" class="text-sm text-ink-gray-6">Loading calls…</p>
          <p v-else-if="!active.length && !waiting.length && !wrapUp.length" class="text-sm text-ink-gray-6">No calls waiting or in progress.</p>
          <section v-if="active.length" aria-label="Current calls">
            <article v-for="record in active" :key="record.id" class="grid gap-2 border-b border-outline-gray-2 py-2 first:pt-0 last:border-0">
              <div class="flex items-center justify-between gap-2">
                <span class="min-w-0 truncate text-sm font-semibold">{{ record.lead_name }}</span>
                <Badge :label="stateLabel(record)" :theme="tone(record.state)" />
              </div>
              <div class="flex flex-wrap items-center gap-2 text-xs text-ink-gray-6">
                <span v-if="record.recipient">{{ record.recipient }}</span>
                <span v-if="record.connected_at" class="tabular-nums">{{ callDuration(secondsSince(record.connected_at)) }}</span>
              </div>
              <div class="flex flex-wrap gap-2">
                <template v-if="record === ringing">
                  <Button size="sm" variant="solid" icon-left="lucide-phone" :loading="busy === record.id" @click="inbound(record, 'Answer')">Answer call</Button>
                  <Button size="sm" variant="outline" :disabled="!!busy" @click="inbound(record, 'Miss')">Decline</Button>
                </template>
                <Button v-if="record.state === 'In Progress'" size="sm" theme="red" variant="solid" icon-left="lucide-phone-off" :loading="busy === record.id" @click="end(record)">End call</Button>
                <Button size="sm" variant="ghost" icon-left="lucide-clipboard-pen-line" @click="emit('open', record)">Call details</Button>
              </div>
            </article>
          </section>
          <section v-if="waiting.length" aria-label="Waiting calls">
            <h3 class="mb-1.5 text-sm font-semibold">Waiting <span class="ml-1 text-ink-gray-6">{{ waiting.length }}</span></h3>
            <ul class="divide-y divide-outline-gray-1">
              <li v-for="record in waiting" :key="record.name" class="flex min-h-9 items-center gap-2 py-1.5 text-sm">
                <Icon name="lucide-clock" class="size-3.5 shrink-0 text-ink-gray-6" />
                <span class="mr-auto">{{ record.uc_route }}</span>
                <span class="shrink-0 tabular-nums text-ink-gray-6">{{ callDuration(secondsSince(record.start_time)) }}</span>
                <Button v-if="manager" size="sm" variant="ghost" icon="lucide-phone-off" aria-label="Simulate caller hanging up" title="Simulate caller hanging up" :loading="busy === record.name" @click="command('calls.abandon_waiting', { name: record.name }, record.name)" />
              </li>
            </ul>
          </section>
          <section v-if="wrapUp.length" aria-label="Calls to wrap up">
            <h3 class="mb-1.5 text-sm font-semibold">Wrap-up <span class="ml-1 text-ink-gray-6">{{ wrapUp.length }}</span></h3>
            <ul class="divide-y divide-outline-gray-1">
              <li v-for="record in wrapUp" :key="record.id" class="flex items-center justify-between gap-2 py-1.5">
                <span class="truncate text-sm">{{ record.lead_name }}</span>
                <Button size="sm" variant="outline" @click="emit('open', record)">Save summary</Button>
              </li>
            </ul>
          </section>
        </div>
      </aside>
    </div>
  </Teleport>
</template>
