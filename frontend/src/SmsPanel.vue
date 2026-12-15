<script setup>
import { computed, inject, ref, watch } from 'vue'
import { Badge, Button, Select, Textarea, TextInput } from 'frappe-ui'
import { call, date, tone } from './api'
import { leadDraft, workspaceContext } from './leadWorkspace'
import ChannelConsent from './ChannelConsent.vue'

const props = defineProps({ visible: { type: Boolean, default: true } })
const { detail, boot, sending, action, send } = inject(workspaceContext)
const lead = computed(() => detail.value.lead)
const endpoint = computed(() => detail.value.endpoints.find(row => row.channel === 'SMS'))
const draft = computed(() => leadDraft(lead.value.name, 'SMS', endpoint.value?.name, boot.value.user))
const templateSearch = ref('')
const templates = computed(() => boot.value.templates.filter(row => row.channel === 'SMS' && row.dlt_content_id
  && row.provider_account === endpoint.value?.provider_account
  && (row.name === draft.value.template || row.title.toLowerCase().includes(templateSearch.value.trim().toLowerCase()))))
const preview = ref(null)
const canSend = computed(() => preview.value?.endpoint === endpoint.value?.name && !!preview.value
  && endpoint.value?.operations?.template.allowed && templates.value.some(row => row.name === draft.value.template))
const history = ref([])
const showMore = ref(false)
const problem = ref('')
let count = 35
let previewRequest = 0
let historyRequest = 0

async function loadHistory(more = false) {
  if (!props.visible) return
  if (more) count += 35
  const request = ++historyRequest
  try {
    const result = await call('sms.history', { lead: lead.value.name, count })
    if (request !== historyRequest) return
    history.value = result.items
    showMore.value = result.has_more
  } catch (err) { if (request === historyRequest) problem.value = err.message }
}

watch([() => props.visible, () => detail.value.outbox.filter(row => row.channel === 'SMS').map(row => row.name + row.state).join('|')], () => loadHistory(), { immediate: true })
watch([() => props.visible, () => draft.value.template, () => lead.value.modified, () => endpoint.value?.name], async ([visible, template]) => {
  const request = ++previewRequest
  preview.value = null
  problem.value = ''
  if (!visible || !template) return
  try {
    const data = await call('sms.preview', { lead: lead.value.name, template })
    if (request === previewRequest) preview.value = data
  } catch (err) { if (request === previewRequest) problem.value = err.message }
}, { immediate: true })

function submit() {
  if (!canSend.value) return
  const current = draft.value
  send({ channel: 'SMS', template: current.template, expected_endpoint: preview.value.endpoint,
    preview_key: preview.value.preview_key }, () => { current.template = '' })
}

const currency = new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' })
</script>

<template>
  <section class="channel-panel" aria-label="SMS messaging">
    <header class="channel-header">
      <div class="channel-toolbar">
        <span class="font-medium">{{ endpoint?.phone_e164 || 'Recipient unavailable' }}</span>
        <ChannelConsent channel="SMS" :endpoint="endpoint" />
      </div>
      <p v-if="!endpoint || endpoint.blocked_reason" class="channel-notice" role="status">{{ endpoint?.blocked_reason || 'A verified SMS recipient is required.' }}</p>
    </header>
    <div class="dock-body">
      <form class="communication-form" @submit.prevent="submit">
        <TextInput v-model="templateSearch" type="search" aria-label="Filter SMS templates" placeholder="Find an approved SMS template" />
        <label class="grid gap-1 text-sm">Approved SMS template<Select v-model="draft.template" :options="[{ label: 'Choose a template', value: '' }, ...templates.map(row => ({ label: row.title, value: row.name }))]" /></label>
        <label class="grid gap-1 text-sm">Message preview
          <Textarea :model-value="preview?.body || ''" :rows="3" readonly placeholder="Choose a template to preview the SMS" />
        </label>
        <p class="text-xs text-ink-gray-6">Approved templates use the applicant’s saved details.</p>
        <p v-if="problem" role="alert" class="text-sm text-ink-red-7">{{ problem }}</p>
        <template v-if="preview">
          <div class="flex flex-wrap gap-2"><Badge :label="preview.encoding === 'UTF-16' ? 'Unicode (UTF-16)' : preview.encoding" /><Badge :label="`${preview.characters} characters · ${preview.units} units`" /><Badge :label="`${preview.segments} segments · ${currency.format(preview.cost_paise / 100)} simulated`" theme="blue" /></div>
          <details class="text-sm">
            <summary class="cursor-pointer">Sender and template details</summary>
            <dl class="dock-details mt-2">
              <div v-for="(value, key) in preview.variables" :key="key"><dt>{{ key === 'first_name' ? 'First name' : 'Programme' }}</dt><dd>{{ value }}</dd></div>
              <div><dt>Sender ID</dt><dd>{{ preview.sender }}</dd></div>
              <div><dt>DLT template ID</dt><dd>{{ preview.template_id }}</dd></div>
              <div><dt>DLT entity ID</dt><dd>{{ preview.entity }}</dd></div>
            </dl>
          </details>
        </template>
        <div class="form-actions"><Button type="submit" variant="solid" icon-left="lucide-send" :loading="sending" :disabled="!canSend">Queue SMS</Button></div>
      </form>
      <h2 class="mb-2 mt-5 text-lg font-semibold">Delivery history</h2>
      <p v-if="!history.length" class="dock-empty">No SMS requests for this applicant.</p>
      <article v-for="item in history" :key="item.name" class="grid gap-1 border-b border-outline-gray-2 py-2.5">
        <div class="flex flex-wrap items-center justify-between gap-2"><time class="text-sm text-ink-gray-6">{{ date(item.creation, true) }}</time><Badge :label="item.state === 'Accepted' ? 'Provider accepted' : item.state" :theme="tone(item.state)" /></div>
        <p class="whitespace-pre-wrap break-words">{{ item.content }}</p>
        <p v-if="item.sms_segments" class="text-xs text-ink-gray-6">{{ item.sms_encoding }} · {{ item.sms_segments }} segments</p>
        <p v-if="['Unknown', 'Failed', 'Suppressed', 'Cancelled'].includes(item.state)" class="text-sm text-ink-gray-7">{{ item.reason }}</p>
        <div class="flex flex-wrap gap-2">
          <Button v-if="item.can_retry && !endpoint?.blocked_reason" variant="outline" size="sm" @click="action('sms_retry', item)">Retry rejected SMS</Button>
          <Button v-if="item.state === 'Queued'" variant="ghost" size="sm" @click="action('cancel', item)">Cancel request</Button>
        </div>
      </article>
      <Button v-if="showMore" variant="ghost" size="sm" @click="loadHistory(true)">Load older SMS</Button>
    </div>
  </section>
</template>
