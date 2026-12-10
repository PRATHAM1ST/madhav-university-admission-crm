<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { Alert, Avatar, Badge, Button, Icon, Select, TabButtons, Textarea } from 'frappe-ui'
import { date, plain, tone } from './api'

const props = defineProps({ data: Object, boot: Object, sending: Boolean })
const emit = defineEmits(['action', 'update', 'send'])
const channel = ref('WhatsApp')
const template = ref('')
const reply = ref('')
const timeline = ref(null)
const lead = computed(() => props.data.lead)
const endpoint = computed(() => props.data.endpoints.find(x => x.channel === channel.value))
const templates = computed(() => props.boot.templates.filter(x => x.channel === channel.value))
const selectedTemplate = computed(() => templates.value.find(x => x.name === template.value))
const body = computed(() => selectedTemplate.value ? selectedTemplate.value.body.replaceAll('{first_name}', lead.value.first_name || '').replaceAll('{programme}', lead.value.uc_programme || '') : reply.value)
const activity = computed(() => [
  ...props.data.incoming.map(x => ({ ...x, kind: 'incoming' })),
  ...props.data.outbox.map(x => ({ ...x, kind: 'outbox' })),
  ...props.data.notes.map(x => ({ ...x, kind: 'note' })),
].sort((a, b) => a.creation.localeCompare(b.creation)))
watch([channel, () => lead.value.name], () => { template.value = ''; reply.value = '' })
watch(() => activity.value.length, async () => { await nextTick(); if (timeline.value) timeline.value.scrollTop = timeline.value.scrollHeight }, { immediate: true })
function send() {
  emit('send', {
    channel: channel.value, template: template.value || null,
    operation: template.value ? 'Template' : 'Reply', content: template.value ? '' : reply.value,
  }, () => { template.value = ''; reply.value = '' })
}
</script>

<template>
  <div class="mx-auto flex max-w-screen-xl flex-col gap-5">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div class="flex items-center gap-3">
        <Avatar :label="lead.lead_name" size="xl" />
        <div><h1 class="text-2xl font-semibold">{{ lead.lead_name }}</h1><p class="mt-1 flex flex-wrap items-center gap-2 text-base text-ink-gray-6">{{ lead.uc_programme }} · {{ lead.uc_cycle }} <Badge v-if="lead.uc_is_demo" label="Fictional applicant" /></p></div>
      </div>
      <div class="flex gap-2"><Button variant="outline" icon-left="lucide-plus" @click="emit('action', 'note')">Add note</Button><Button variant="solid" icon-left="lucide-phone" @click="emit('action', 'call')">Simulate call</Button></div>
    </div>
    <div class="workspace-grid">
      <section class="min-w-0 overflow-hidden rounded-8 border border-outline-gray-2">
        <div class="flex flex-wrap items-center justify-between gap-3 border-b border-outline-gray-2 px-4 py-3"><h2 class="text-lg font-semibold">Activity</h2><Badge :label="lead.uc_stage" :theme="tone(lead.uc_stage)" /></div>
        <div class="flex flex-wrap gap-3 border-b border-outline-gray-2 px-4 py-3 text-sm text-ink-gray-6"><span class="inline-flex items-center gap-1.5"><Icon name="lucide-phone" class="size-4" />{{ lead.mobile_no }}</span><span v-if="lead.email" class="inline-flex items-center gap-1.5"><Icon name="lucide-mail" class="size-4" />{{ lead.email }}</span><span v-if="lead.uc_city" class="inline-flex items-center gap-1.5"><Icon name="lucide-map-pin" class="size-4" />{{ lead.uc_city }}</span></div>
        <div ref="timeline" class="flex min-h-44 max-h-96 flex-col gap-4 overflow-auto p-4">
          <div v-if="!activity.length" class="m-auto py-6 text-center text-ink-gray-6">No activity yet. Add a note or send a simulated message.</div>
          <article v-for="item in activity" :key="`${item.kind}-${item.name}`" class="max-w-[90%] break-words" :class="item.kind === 'outbox' ? 'self-end' : 'self-start'">
            <div class="mb-1 flex flex-wrap items-center gap-2 text-sm text-ink-gray-6" :class="item.kind === 'outbox' ? 'justify-end' : ''"><Icon :name="item.kind === 'note' ? 'lucide-sticky-note' : item.channel === 'Voice' ? 'lucide-phone' : 'lucide-message-circle'" class="size-4" />{{ item.kind === 'note' ? item.comment_by || 'Note' : item.channel }} · {{ date(item.creation, true) }}</div>
            <p class="whitespace-pre-wrap rounded-8 bg-surface-gray-2 px-3 py-2.5 text-base">{{ item.kind === 'note' ? plain(item.content) : item.content }}</p>
            <div v-if="item.kind === 'outbox'" class="mt-1 flex flex-wrap items-center justify-end gap-2"><Badge :label="item.state" :theme="tone(item.state)" /><span v-if="item.sms_segments" class="text-sm text-ink-gray-6">{{ item.sms_segments }} SMS segment(s)</span><Button v-if="item.state === 'Unknown'" size="sm" variant="ghost" @click="emit('action', 'receipt', item)">Resolve simulation</Button><Button v-if="item.state === 'Queued'" size="sm" variant="ghost" @click="emit('action', 'cancel', item)">Cancel</Button></div>
            <p v-if="item.reason && ['Unknown', 'Failed', 'Suppressed', 'Cancelled'].includes(item.state)" class="mt-1 text-sm text-ink-gray-6">{{ item.reason }}</p>
          </article>
        </div>
        <form class="flex flex-col gap-3 border-t border-outline-gray-2 p-4" @submit.prevent="send">
          <div class="flex flex-wrap items-center justify-between gap-2"><TabButtons v-model="channel" :options="[{ label: 'WhatsApp', value: 'WhatsApp' }, { label: 'SMS', value: 'SMS' }]" /><Badge v-if="endpoint?.reply_window_open && channel === 'WhatsApp'" label="Reply window open" theme="green" /></div>
          <Alert v-if="endpoint?.blocked_reason" :title="endpoint.blocked_reason" theme="amber" />
          <Select v-model="template" aria-label="Message template" :options="[{ label: 'Choose an approved template', value: '' }, ...templates.map(t => ({ label: t.title, value: t.name }))]" placeholder="Choose an approved template" />
          <Textarea :model-value="body" :readonly="!!selectedTemplate || channel === 'SMS' || !endpoint?.reply_window_open" aria-label="Message content" :rows="3" maxlength="2000" placeholder="Preview an approved template or write a WhatsApp reply" @update:model-value="value => reply = value" />
          <div class="flex flex-wrap justify-between gap-2">
            <div class="flex flex-wrap gap-2">
              <Button variant="outline" icon-left="lucide-book-open" @click.prevent="emit('action', 'reference')">Find resources</Button>
              <Button variant="ghost" icon-left="lucide-flask-conical" @click.prevent="emit('action', 'incoming')">Simulate an applicant reply</Button>
            </div>
            <Button variant="solid" type="submit" :loading="sending" :disabled="!endpoint || !!endpoint.blocked_reason || !body.trim()" icon-left="lucide-send">Simulate {{ channel }} message</Button>
          </div>
        </form>
      </section>
      <aside class="flex flex-col gap-4">
        <section class="flex flex-col gap-3 rounded-8 border border-outline-gray-2 p-4">
          <h2 class="font-semibold">Enquiry details</h2>
          <label class="flex flex-col gap-1.5 text-sm text-ink-gray-6">Admission stage<Select :model-value="lead.uc_stage" :options="boot.stages" @update:model-value="stage => emit('update', { stage })" /></label>
          <label class="flex flex-col gap-1.5 text-sm text-ink-gray-6">Priority<Select :model-value="lead.uc_priority" :options="['Normal', 'High']" @update:model-value="priority => emit('update', { priority })" /></label>
          <div class="flex items-center justify-between gap-2"><div><div class="text-sm text-ink-gray-6">Assigned to</div><div>{{ lead.assigned_name || lead.lead_owner || 'Unassigned' }}</div></div><Button v-if="boot.is_manager" variant="ghost" size="sm" @click="emit('action', 'reassign')">Reassign</Button></div>
          <a class="inline-flex items-center gap-1.5 text-sm text-ink-gray-7 hover:underline" :href="`/app/crm-lead/${lead.name}`"><Icon name="lucide-external-link" class="size-4" />{{ lead.name }}</a>
        </section>
        <section class="rounded-8 border border-outline-gray-2 p-4">
          <h2 class="mb-2 font-semibold">Contact permissions</h2>
          <div v-for="ep in data.endpoints" :key="ep.name" class="flex items-center justify-between gap-2 border-b border-outline-gray-1 py-2 last:border-b-0"><span>{{ ep.channel }}</span><Badge :label="ep.blocked_reason ? 'Paused' : 'Allowed'" :theme="ep.blocked_reason ? 'amber' : 'green'" /><Button size="sm" variant="ghost" @click="emit('action', 'consent', ep)">{{ ep.has_consent ? 'Revoke' : 'Record' }}</Button></div>
        </section>
        <section class="rounded-8 border border-outline-gray-2 p-4">
          <div class="mb-2 flex items-center justify-between gap-2"><h2 class="font-semibold">Recent calls</h2><a href="#/calls" class="text-sm text-ink-gray-6 hover:underline">Call history</a></div>
          <p v-if="!data.calls.items.length" class="text-sm text-ink-gray-6">No calls logged for this enquiry.</p>
          <button v-for="record in data.calls.items.slice(0, 3)" :key="record.id" class="flex w-full items-center justify-between gap-2 rounded-8 p-2 text-left hover:bg-surface-gray-2" @click="emit('action', 'call', record)">
            <span><span class="block font-medium">{{ record.outcome || record.direction + ' call' }}</span><span class="mt-1 block text-sm text-ink-gray-6">{{ date(record.creation, true) }}</span></span>
            <Badge :label="record.state === 'In Progress' ? 'Connected' : record.state" :theme="tone(record.state)" />
          </button>
        </section>
        <section class="rounded-8 border border-outline-gray-2 p-4">
          <h2 class="mb-2 font-semibold">Follow-ups</h2>
          <p v-if="!data.tasks.length" class="mb-2 text-sm text-ink-gray-6">No open follow-ups.</p>
          <div v-for="task in data.tasks" :key="task.name" class="flex justify-between gap-2 border-b border-outline-gray-1 py-2"><div>{{ plain(task.description) }}<div class="mt-1 text-sm text-ink-gray-6">{{ date(task.uc_due_at || task.date, true) }}</div></div><Button variant="ghost" icon="lucide-check" aria-label="Mark follow-up done" @click="emit('action', 'complete', task)" /></div>
          <Button variant="ghost" icon-left="lucide-plus" class="mt-2" @click="emit('action', 'note')">Schedule follow-up</Button>
        </section>
      </aside>
    </div>
  </div>
</template>
