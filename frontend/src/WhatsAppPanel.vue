<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Badge, Button, Icon, Select, Textarea, TextInput } from 'frappe-ui'
import { call, date } from './api'
import { leadDraft, workspaceContext } from './leadWorkspace'
import WhatsAppTemplates from './WhatsAppTemplates.vue'
import ChannelConsent from './ChannelConsent.vue'

const props = defineProps({ visible: { type: Boolean, default: true } })
const { detail, boot, sending, action, send, refreshTemplates } = inject(workspaceContext)
const lead = computed(() => detail.value.lead)
const endpoint = computed(() => detail.value.endpoints.find(row => row.channel === 'WhatsApp'))
const draft = computed(() => leadDraft(lead.value.name, 'WhatsApp'))
const templates = computed(() => boot.value.templates.filter(row => row.channel === 'WhatsApp'))
const template = computed(() => templates.value.find(row => row.name === draft.value.template))
const fields = computed(() => [...new Set((template.value?.body || '').match(/\{\w+\}/g) || [])])
const body = computed(() => template.value ? template.value.body
  .replaceAll('{first_name}', lead.value.first_name || '')
  .replaceAll('{programme}', lead.value.uc_programme || '') : draft.value.reply)
const canSend = computed(() => !!endpoint.value && !endpoint.value.blocked_reason
  && (!!body.value.trim() || (!!draft.value.attachment && !template.value))
  && (!!template.value || endpoint.value.reply_window_open))
const canReply = computed(() => endpoint.value?.reply_window_open && !endpoint.value.blocked_reason)
const query = ref('')
const scroll = ref(null)
const items = ref([])
const before = ref(null)
const unread = ref(0)
const loading = ref(false)
const problem = ref('')
const reactingTo = ref('')
const uploading = ref(false)
const fileInput = ref(null)
let latestRequest = 0
let searchTimer
const delivery = {
  Queued: ['Queued', 'clock'], Dispatching: ['Sending', 'loader-circle'],
  Accepted: ['Provider accepted', 'clock'], Sent: ['Sent', 'check'],
  Delivered: ['Delivered', 'check-check'], Read: ['Read', 'check-check'],
  Failed: ['Failed', 'circle-alert'], Unknown: ['Awaiting reconciliation', 'circle-help'],
  Suppressed: ['Suppressed', 'ban'], Cancelled: ['Cancelled', 'ban'],
}
const quickReplies = ['How can I help with your application?', 'Thank you for confirming.', '😊', '👍']
const lastIncoming = computed(() => items.value.findLast(row => row.incoming))
const revision = computed(() => JSON.stringify([
  ...detail.value.outbox.filter(row => row.channel === 'WhatsApp').map(row => [row.name, row.state]),
  ...detail.value.incoming.map(row => row.name),
]))

async function load(older = false) {
  if (!props.visible) return
  const request = ++latestRequest
  const area = scroll.value
  const oldHeight = area?.scrollHeight || 0
  const oldTop = area?.scrollTop || 0
  const restoring = !items.value.length && !query.value.trim() && !older
  const atBottom = !area || area.scrollTop + area.clientHeight + 60 >= oldHeight
  loading.value = true
  problem.value = ''
  try {
    const result = await call('whatsapp.conversation', { lead: lead.value.name, before: older ? before.value : '', query: query.value.trim() })
    if (request !== latestRequest) return
    const existing = new Map(items.value.map(row => [row.item_key, row]))
    if (older) items.value = [...result.items.filter(row => !existing.has(row.item_key)), ...items.value]
    else {
      const olderRows = before.value && items.value.length > result.items.length && !query.value.trim()
        ? items.value.filter(row => row.creation < (result.items[0]?.creation || '')) : []
      items.value = [...olderRows, ...result.items]
      if (!olderRows.length) before.value = result.before
    }
    if (older) before.value = result.before
    unread.value = result.unread
    await nextTick()
    const rendered = scroll.value
    if (!rendered) return
    if (older) rendered.scrollTop = oldTop + rendered.scrollHeight - oldHeight
    else if (restoring && draft.value.chatScroll && !draft.value.chatScroll.bottom) rendered.scrollTop = draft.value.chatScroll.top
    else if (query.value.trim()) rendered.scrollTop = 0
    else if (atBottom || !oldHeight) rendered.scrollTop = rendered.scrollHeight
  } catch (err) {
    if (request === latestRequest) problem.value = err.message
  } finally {
    if (request === latestRequest) loading.value = false
  }
}

watch(() => props.visible, (visible) => {
  if (visible) load()
  else latestRequest++
}, { immediate: true })
watch(revision, () => load())
watch(query, () => {
  clearTimeout(searchTimer)
  const request = ++latestRequest
  searchTimer = setTimeout(() => {
    if (request === latestRequest) {
      items.value = []
      before.value = null
      load()
    }
  }, 250)
})
onBeforeUnmount(() => { latestRequest++; clearTimeout(searchTimer) })

function rememberScroll(event) {
  const area = event.currentTarget
  if (!query.value.trim() && area.clientHeight) {
    draft.value.chatScroll = { top: area.scrollTop, bottom: area.scrollTop + area.clientHeight + 60 >= area.scrollHeight }
  }
}

async function markRead() {
  if (!lastIncoming.value) return
  try {
    await call('whatsapp.mark_read', { lead: lead.value.name, message: lastIncoming.value.name }, true)
    unread.value = 0
  } catch (err) { problem.value = err.message }
}

function quote(item) {
  draft.value.replyTo = { key: item.item_key, content: item.content }
  draft.value.template = ''
}

function react(item, emoji) {
  send({ channel: 'WhatsApp', operation: 'Reply', reply_to: item.item_key, reaction: emoji,
    expected_endpoint: endpoint.value.name }, () => { reactingTo.value = '' })
}

async function attach(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file || !canReply.value || uploading.value) return
  if (file.size > 3 * 1024 * 1024) {
    problem.value = 'Choose an attachment of up to 3 MB.'
    return
  }
  const current = draft.value
  const applicant = lead.value.name
  uploading.value = true
  problem.value = ''
  try {
    const reader = new FileReader()
    const content = await new Promise((resolve, reject) => {
      reader.onload = () => resolve(reader.result.split(',')[1])
      reader.onerror = reject
      reader.readAsDataURL(file)
    })
    current.attachment = await call('whatsapp_media.attach', { lead: applicant, filename: file.name, content }, true)
  } catch (err) { problem.value = err.message || 'The browser could not read this file.' }
  finally { uploading.value = false }
}

async function copy(content) {
  try { await navigator.clipboard.writeText(content) }
  catch { problem.value = 'The browser could not copy this message.' }
}

function submit() {
  if (!canSend.value) return
  const current = draft.value
  send({
    channel: 'WhatsApp',
    expected_endpoint: endpoint.value.name,
    template: current.template || null,
    operation: current.template ? 'Template' : 'Reply',
    content: current.template || current.attachment?.kind === 'audio' ? '' : current.reply,
    ...(current.template || !current.replyTo ? {} : { reply_to: current.replyTo.key }),
    ...(current.template || !current.attachment ? {} : { attachment: current.attachment.file }),
  }, () => { current.template = ''; current.reply = ''; current.replyTo = null; current.attachment = null })
}
</script>

<template>
  <section class="wa-panel" aria-label="WhatsApp conversation">
    <header class="wa-header">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="font-semibold">WhatsApp conversation</div>
        <Badge :label="endpoint?.reply_window_open ? 'Reply window open' : 'Template required'" :theme="endpoint?.reply_window_open ? 'green' : 'amber'" />
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <TextInput v-model="query" class="min-w-32 flex-1" icon-left="lucide-search" aria-label="Search WhatsApp history" placeholder="Search messages" />
        <Button v-if="unread && !query && lastIncoming" variant="outline" size="sm" @click="markRead">Mark {{ unread }} read</Button>
        <span v-if="endpoint?.reply_window_open" class="text-xs text-ink-gray-6">Closes {{ date(endpoint.reply_window_ends, true) }}</span>
      </div>
      <p v-if="problem" role="alert" class="text-sm text-red-800">{{ problem }}</p>
      <ChannelConsent channel="WhatsApp" :endpoint="endpoint" />
    </header>
    <div ref="scroll" class="wa-conversation" aria-label="Message history" @scroll.passive="rememberScroll">
      <Button v-if="before" class="mx-auto" variant="outline" :loading="loading" @click="load(true)">Load older</Button>
      <p v-if="!items.length" class="dock-empty">{{ loading ? 'Loading messages…' : query ? 'No matching messages.' : 'No messages yet.' }}</p>
      <template v-for="(item, index) in items" :key="item.item_key">
        <p v-if="index === 0 || item.creation.slice(0, 10) !== items[index - 1].creation.slice(0, 10)" class="wa-day">{{ date(item.creation) }}</p>
        <article class="wa-bubble" :class="item.incoming ? 'incoming' : 'outgoing'">
          <blockquote v-if="item.quoted_message">{{ item.quoted_message }}</blockquote>
          <img v-if="item.media?.kind === 'image'" :src="item.media.url" :alt="item.media.filename" loading="lazy" class="mb-1 max-h-52 max-w-full rounded-8 object-contain" />
          <video v-if="item.media?.kind === 'video'" controls preload="none" :src="item.media.url" class="mb-1 max-h-52 max-w-full" />
          <audio v-if="item.media?.kind === 'audio'" controls preload="none" :src="item.media.url" class="mb-1 max-w-full" />
          <a v-if="item.media" :href="item.media.url" :download="item.media.filename" class="text-teal-800 underline">{{ item.media.filename }}</a>
          <p v-if="item.content !== item.media?.filename" class="whitespace-pre-wrap" :aria-label="item.reaction ? 'Reaction' : undefined">{{ item.content }}</p>
          <div class="flex flex-wrap items-center justify-end gap-1.5 text-xs text-ink-gray-6">
            <span>{{ date(item.creation, true) }}</span>
            <span v-if="delivery[item.state]" class="flex items-center gap-1" :class="{ 'text-blue-700': item.state === 'Read' }" :title="delivery[item.state][0]">
              <Icon :name="'lucide-' + delivery[item.state][1]" class="size-3.5" />
              <span class="sr-only">{{ delivery[item.state][0] }}</span>
            </span>
            <Button v-if="item.provider_id?.startsWith('wamid.') && !item.reaction && canReply" icon="lucide-reply" size="sm" variant="ghost" aria-label="Quote message" @click="quote(item)" />
            <Button v-if="item.provider_id?.startsWith('wamid.') && !item.reaction && canReply" icon="lucide-smile-plus" size="sm" variant="ghost" aria-label="React to message" @click="reactingTo = reactingTo === item.item_key ? '' : item.item_key" />
            <Button icon="lucide-copy" size="sm" variant="ghost" aria-label="Copy message" @click="copy(item.content)" />
          </div>
          <div v-if="reactingTo === item.item_key" class="flex flex-wrap gap-1">
            <Button v-for="emoji in ['👍', '❤️', '😊', '🙏']" :key="emoji" :disabled="sending" size="sm" variant="outline" @click="react(item, emoji)">{{ emoji }}</Button>
          </div>
          <p v-if="['Unknown', 'Failed', 'Suppressed'].includes(item.state)" class="text-xs text-ink-gray-7">{{ item.reason }}</p>
          <Button v-if="item.state === 'Unknown'" size="sm" variant="ghost" @click="action('receipt', { ...item, channel: 'WhatsApp' })">Resolve simulation</Button>
          <Button v-if="item.state === 'Queued'" size="sm" variant="ghost" @click="action('cancel', item)">Cancel request</Button>
          <Button v-if="item.state === 'Delivered'" size="sm" variant="ghost" @click="action('read_receipt', item)">Simulate read</Button>
        </article>
      </template>
    </div>
    <form class="dock-composer" @submit.prevent="submit">
      <p v-if="draft.replyTo && !template" class="flex items-center justify-between gap-2 rounded-8 border-l-2 border-teal-600 bg-teal-50 p-2 text-sm"><span class="truncate">{{ draft.replyTo.content }}</span><Button type="button" icon="lucide-x" variant="ghost" aria-label="Remove quoted message" @click="draft.replyTo = null" /></p>
      <Select v-model="draft.template" aria-label="WhatsApp template" :options="[{ label: 'Choose approved template', value: '' }, ...templates.map(row => ({ label: row.title, value: row.name }))]" />
      <small v-if="template && fields.length" class="text-ink-gray-6">Variables filled from the applicant record{{ fields.includes('{first_name}') ? ' · First name' : '' }}{{ fields.includes('{programme}') ? ' · Programme' : '' }}</small>
      <strong v-if="template?.header_text">{{ template.header_text }}</strong>
      <Textarea v-if="template || (endpoint?.reply_window_open && draft.attachment?.kind !== 'audio')" :model-value="body" :readonly="!!template || !!endpoint?.blocked_reason" :rows="2" :maxlength="draft.attachment && !template ? 1024 : 2000" :aria-label="template ? 'Template preview' : 'WhatsApp reply'" :placeholder="draft.attachment ? 'Add an optional caption' : 'Write a reply'" @update:model-value="draft.reply = $event" />
      <small v-if="template?.footer_text">{{ template.footer_text }}</small>
      <small v-if="template?.quick_reply_buttons" class="text-ink-gray-6">Quick replies · {{ template.quick_reply_buttons.split('\n').join(' · ') }}</small>
      <div v-if="!template && endpoint?.reply_window_open && !endpoint.blocked_reason" class="flex flex-wrap gap-1">
        <input ref="fileInput" type="file" class="hidden" accept="image/jpeg,image/png,application/pdf,video/mp4,audio/mp4,audio/mpeg,.m4a" @change="attach" />
        <Button v-if="!draft.attachment" type="button" size="sm" variant="outline" icon-left="lucide-paperclip" :loading="uploading" @click="fileInput.click()">Attach file</Button>
        <Button v-else type="button" size="sm" variant="outline" icon-left="lucide-x" @click="draft.attachment = null">Remove {{ draft.attachment.filename }}</Button>
        <Button v-for="reply in draft.attachment ? [] : quickReplies" :key="reply" size="sm" variant="outline" type="button" @click="draft.reply = (draft.reply + (draft.reply ? ' ' : '') + reply).slice(0, 2000)">{{ reply }}</Button>
      </div>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <Button v-if="endpoint?.mapping_status === 'Verified'" variant="ghost" type="button" size="sm" @click="action('incoming')">Simulate applicant reply</Button>
        <Button variant="solid" icon-left="lucide-send" type="submit" :loading="sending" :disabled="!canSend">Queue WhatsApp</Button>
      </div>
      <WhatsAppTemplates v-if="boot.is_manager" @changed="refreshTemplates" />
    </form>
  </section>
</template>
