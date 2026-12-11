<script setup>
import { computed, inject, onUnmounted, ref } from 'vue'
import { Alert, Badge, Button, Icon, Select } from 'frappe-ui'
import LeadMessage from './LeadMessage.vue'
import ReferencePanel from './ReferencePanel.vue'
import WhatsAppPanel from './WhatsAppPanel.vue'
import { date, plain, tone } from './api'
import { workspaceContext } from './leadWorkspace'

const props = defineProps({ params: Object, panel: String })
const { detail, boot, action, update, refresh } = inject(workspaceContext)
const id = computed(() => props.panel || props.params?.api.id)
const visible = ref(props.params?.api.isVisible ?? true)
const visibility = props.params?.api.onDidVisibilityChange(event => { visible.value = event.isVisible })
onUnmounted(() => visibility?.dispose())
const lead = computed(() => detail.value.lead)
const voice = computed(() => detail.value.endpoints.find(row => row.channel === 'Voice'))
const activity = computed(() => [
  ...detail.value.outbox.map(row => ({ ...row, label: row.channel, key: 'out-' + row.name })),
  ...detail.value.incoming.map(row => ({ ...row, label: 'Incoming WhatsApp', key: 'in-' + row.name })),
  ...detail.value.notes.map(row => ({ ...row, label: 'Note', content: plain(row.content), key: 'note-' + row.name })),
].sort((a, b) => b.creation.localeCompare(a.creation) || b.key.localeCompare(a.key)))
</script>

<template>
  <WhatsAppPanel v-if="id === 'whatsapp'" :visible="visible" />
  <LeadMessage v-else-if="id === 'sms'" channel="SMS" />
  <section v-else class="dock-body h-full">
    <template v-if="id === 'applicant'">
      <div class="grid gap-4">
        <dl class="dock-details">
          <div><dt>Phone</dt><dd>{{ lead.mobile_no || '—' }}</dd></div>
          <div><dt>Email</dt><dd>{{ lead.email || '—' }}</dd></div>
          <div><dt>City</dt><dd>{{ lead.uc_city || '—' }}</dd></div>
          <div><dt>Source</dt><dd>{{ lead.uc_source_label || '—' }}</dd></div>
        </dl>
        <label class="grid gap-1 text-sm">Admission stage<Select :model-value="lead.uc_stage" :options="boot.stages" @update:model-value="stage => update({ stage })" /></label>
        <label class="grid gap-1 text-sm">Priority<Select :model-value="lead.uc_priority" :options="['Normal', 'High']" @update:model-value="priority => update({ priority })" /></label>
        <div class="flex flex-wrap items-center justify-between gap-2"><div><div class="text-sm text-ink-gray-6">Assigned to</div>{{ lead.assigned_name || lead.lead_owner || 'Unassigned' }}</div><Button v-if="boot.is_manager" variant="ghost" @click="action('reassign')">Reassign</Button></div>
        <a class="flex items-center gap-2 text-sm hover:underline" :href="`/app/crm-lead/${lead.name}`"><Icon name="lucide-external-link" class="size-4" /> Open in Frappe</a>
        <details><summary class="cursor-pointer text-sm font-medium">Contact permissions</summary><div v-for="ep in detail.endpoints" :key="ep.name" class="mt-2 flex flex-wrap items-center justify-between gap-2"><span>{{ ep.channel }}</span><Badge :label="ep.blocked_reason ? 'Paused' : 'Allowed'" :theme="ep.blocked_reason ? 'amber' : 'green'" /><Button size="sm" variant="ghost" @click="action('consent', ep)">{{ ep.has_consent ? 'Revoke' : 'Record' }}</Button></div></details>
      </div>
    </template>
    <template v-else-if="id === 'calling'">
      <div class="mb-3 flex flex-wrap justify-between gap-2"><h2 class="text-lg font-semibold">Call history</h2><Button variant="solid" icon-left="lucide-phone" :disabled="!voice || !!voice.blocked_reason" @click="action('call')">Simulate call</Button></div>
      <Alert v-if="voice?.blocked_reason" :title="voice.blocked_reason" theme="amber" />
      <p v-if="!detail.calls.items.length" class="dock-empty">No calls logged for this applicant.</p>
      <button v-for="record in detail.calls.items" :key="record.id" class="dock-row w-full text-left hover:bg-surface-gray-1" @click="action('call', record)">
        <span>{{ record.outcome || record.direction + ' call' }}<span class="block text-sm text-ink-gray-6">{{ date(record.creation, true) }}</span></span>
        <Badge :label="record.state === 'In Progress' ? 'Connected' : record.state" :theme="tone(record.state)" />
      </button>
    </template>
    <template v-else-if="id === 'activity'">
      <p v-if="!activity.length" class="dock-empty">Applicant activity will appear here.</p>
      <article v-for="item in activity" :key="item.key" class="border-b border-outline-gray-1 py-2 last:border-0">
        <div class="flex flex-wrap justify-between gap-1 text-sm text-ink-gray-6"><strong>{{ item.label }}</strong><span>{{ date(item.creation, true) }}</span></div>
        <p class="mt-1 whitespace-pre-wrap break-words">{{ item.content }}</p>
      </article>
    </template>
    <template v-else-if="id === 'notes'">
      <Button variant="outline" icon-left="lucide-plus" class="mb-2" @click="action('note')">Add note</Button>
      <p v-if="!detail.notes.length" class="dock-empty">No notes yet.</p>
      <article v-for="note in detail.notes" :key="note.name" class="border-b border-outline-gray-1 py-2 last:border-0">
        <p class="text-sm text-ink-gray-6">{{ note.comment_by }} · {{ date(note.creation, true) }}</p>
        <p class="mt-1 whitespace-pre-wrap break-words">{{ plain(note.content) }}</p>
      </article>
    </template>
    <template v-else-if="id === 'tasks'">
      <Button variant="outline" icon-left="lucide-plus" class="mb-2" @click="action('note')">Schedule follow-up</Button>
      <p v-if="!detail.tasks.length" class="dock-empty">No open follow-ups.</p>
      <div v-for="task in detail.tasks" :key="task.name" class="dock-row"><div>{{ plain(task.description) }}<p class="mt-1 text-sm text-ink-gray-6">{{ date(task.uc_due_at || task.date, true) }}</p></div><Button variant="ghost" icon="lucide-check" aria-label="Mark follow-up done" @click="action('complete', task)" /></div>
    </template>
    <ReferencePanel v-else-if="id === 'reference'" :lead-id="lead.name" compact allow-interest @queued="refresh" @interest="refresh" />
  </section>
</template>
