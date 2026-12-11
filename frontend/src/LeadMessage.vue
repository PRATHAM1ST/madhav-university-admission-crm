<script setup>
import { computed, inject } from 'vue'
import { Alert, Badge, Button, Select, Textarea } from 'frappe-ui'
import { date, tone } from './api'
import { leadDraft, workspaceContext } from './leadWorkspace'

const props = defineProps({ channel: String })
const { detail, boot, sending, action, send } = inject(workspaceContext)
const endpoint = computed(() => detail.value.endpoints.find(row => row.channel === props.channel))
const draft = computed(() => leadDraft(detail.value.lead.name, props.channel))
const templates = computed(() => boot.value.templates.filter(row => row.channel === props.channel))
const template = computed(() => templates.value.find(row => row.name === draft.value.template))
const body = computed(() => template.value ? template.value.body
  .replaceAll('{first_name}', detail.value.lead.first_name || '')
  .replaceAll('{programme}', detail.value.lead.uc_programme || '') : draft.value.reply)
const items = computed(() => {
  const outgoing = detail.value.outbox.filter(row => row.channel === props.channel)
  if (props.channel === 'SMS') return outgoing
  return [...outgoing, ...detail.value.incoming.map(row => ({ ...row, incoming: true }))]
    .sort((a, b) => a.creation.localeCompare(b.creation) || a.name.localeCompare(b.name))
})
function submit() {
  const current = draft.value
  send({ channel: props.channel, template: current.template || null, operation: current.template ? 'Template' : 'Reply',
    content: current.template ? '' : current.reply }, () => { current.template = ''; current.reply = '' })
}
</script>

<template>
  <div class="flex h-full min-h-0 flex-col">
    <div class="dock-body flex-1">
      <p v-if="!items.length" class="dock-empty">No {{ channel }} messages yet.</p>
      <article v-for="item in items" :key="item.name" class="mb-3 rounded-8 bg-surface-gray-1 p-3">
        <div class="mb-1 flex flex-wrap items-center justify-between gap-2 text-sm text-ink-gray-6"><span>{{ item.incoming ? 'Applicant' : 'Outgoing' }} · {{ date(item.creation, true) }}</span><Badge v-if="item.state" :label="item.state" :theme="tone(item.state)" /></div>
        <p class="whitespace-pre-wrap break-words">{{ item.content }}</p>
        <p v-if="item.reason && ['Unknown', 'Failed', 'Suppressed'].includes(item.state)" class="mt-1 text-sm text-ink-gray-6">{{ item.reason }}</p>
        <Button v-if="item.state === 'Unknown'" variant="ghost" size="sm" @click="action('receipt', item)">Resolve simulation</Button>
        <Button v-if="item.state === 'Queued'" variant="ghost" size="sm" @click="action('cancel', item)">Cancel</Button>
      </article>
    </div>
    <form class="dock-composer" @submit.prevent="submit">
      <Alert v-if="endpoint?.blocked_reason" :title="endpoint.blocked_reason" theme="amber" />
      <label class="grid gap-1 text-sm">Approved template<Select v-model="draft.template" :options="[{ label: 'Choose a template', value: '' }, ...templates.map(row => ({ label: row.title, value: row.name }))]" /></label>
      <Textarea :model-value="body" :readonly="!!template || channel === 'SMS' || !endpoint?.reply_window_open" aria-label="Message content" :rows="3" maxlength="2000" @update:model-value="draft.reply = $event" />
      <div class="flex flex-wrap items-center justify-between gap-2">
        <Button v-if="channel === 'WhatsApp'" type="button" variant="ghost" @click="action('incoming')">Simulate applicant reply</Button>
        <Button variant="solid" type="submit" :loading="sending" :disabled="!endpoint || !!endpoint.blocked_reason || !body.trim() || (!template && (channel === 'SMS' || !endpoint.reply_window_open))">Queue {{ channel }}</Button>
      </div>
    </form>
  </div>
</template>
