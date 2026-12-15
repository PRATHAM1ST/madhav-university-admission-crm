<script setup>
import { computed, inject, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Button, Dialog, Icon, Select, TextInput, Textarea } from 'frappe-ui'
import { call, date } from './api'
import { leadDraft, workspaceContext } from './leadWorkspace'
import WhatsAppTemplates from './WhatsAppTemplates.vue'
import NativeWhatsAppTemplates from './NativeWhatsAppTemplates.vue'
import ChannelConsent from './ChannelConsent.vue'

const props = defineProps({ visible: { type: Boolean, default: true } })
const { detail, boot, sending, action, send, refresh, refreshTemplates } = inject(workspaceContext)
const lead = computed(() => detail.value.lead)
const endpoint = computed(() => detail.value.endpoints.find(row => row.channel === 'WhatsApp'))
const draft = computed(() => leadDraft(lead.value.name, 'WhatsApp', endpoint.value?.name, boot.value.user))
const templates = computed(() => boot.value.templates.filter(row => row.channel === 'WhatsApp'
  && row.provider_account === endpoint.value?.provider_account))
const template = computed(() => templates.value.find(row => row.name === draft.value.template))
const windowOpen = ref(false)
const templateAllowed = computed(() => endpoint.value?.operations?.template.allowed)
const canReply = computed(() => windowOpen.value && endpoint.value?.operations?.text.allowed)
const replyHint = computed(() => {
  if (!endpoint.value) return 'A verified WhatsApp recipient is required.'
  if (endpoint.value.blocked_reason) return endpoint.value.blocked_reason
  if (!windowOpen.value) return 'The reply window is closed. Choose an approved template.'
  if (draft.value.attachment?.kind === 'audio') return 'Audio messages send without a caption.'
  return ''
})
const canSend = computed(() => draft.value.template
  ? templateAllowed.value && !!template.value
  : canReply.value && (!!draft.value.reply.trim() || !!draft.value.attachment))
let windowDeadline = 0
let windowTimer
function updateWindow() {
  clearTimeout(windowTimer)
  const remaining = windowDeadline - performance.now()
  windowOpen.value = remaining > 0
  if (windowOpen.value) windowTimer = setTimeout(updateWindow, remaining + 1)
}
watch(endpoint, (recipient) => {
  windowDeadline = performance.now() + (recipient?.reply_window_remaining_ms || 0)
  updateWindow()
}, { immediate: true })
const query = ref('')
const searchOpen = ref(false)
const searchInput = ref(null)
const replyInput = ref(null)
const scroll = ref(null)
const items = ref([])
const before = ref(null)
const unread = ref(0)
const loading = ref(false)
const problem = ref('')
const uploading = ref(false)
const fileInput = ref(null)
const dialog = ref('')
const templateChoice = ref('')
const activeMessage = ref(null)
const dialogTitles = {
  template: 'Approved WhatsApp templates', options: 'Message tools',
  review: 'Review WhatsApp templates', message: 'Message actions', reaction: 'React to message',
  nativeTemplates: 'Frappe WhatsApp templates',
}
const preview = computed(() => templates.value.find(row => row.name === templateChoice.value))
const previewText = computed(() => preview.value?.body
  .replaceAll('{first_name}', lead.value.first_name || '')
  .replaceAll('{programme}', lead.value.uc_programme || ''))
const canRespondToMessage = computed(() => canReply.value && !activeMessage.value?.reaction
  && activeMessage.value?.provider_id?.startsWith('wamid.'))
let latestRequest = 0
let searchTimer
const delivery = {
  Queued: ['Queued', 'lucide-clock'], Dispatching: ['Sending', 'lucide-loader-circle'],
  Accepted: ['Provider accepted', 'lucide-clock'], Sent: ['Sent', 'lucide-check'],
  Delivered: ['Delivered', 'lucide-check-check'], Read: ['Read', 'lucide-check-check'],
  Failed: ['Failed', 'lucide-circle-alert'], Unknown: ['Awaiting reconciliation', 'lucide-circle-help'],
  Suppressed: ['Suppressed', 'lucide-ban'], Cancelled: ['Cancelled', 'lucide-ban'],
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
onBeforeUnmount(() => { latestRequest++; clearTimeout(searchTimer); clearTimeout(windowTimer) })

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
    refresh?.()
  } catch (err) { problem.value = err.message }
}

function quote(item) {
  draft.value.replyTo = { key: item.item_key, content: item.content }
  draft.value.template = ''
  dialog.value = ''
  nextTick(() => replyInput.value?.focus())
}

function react(item, emoji) {
  updateWindow()
  if (!canReply.value) return
  send({ channel: 'WhatsApp', operation: 'Reply', reply_to: item.item_key, reaction: emoji,
    expected_endpoint: endpoint.value.name }, () => { dialog.value = '' })
}

async function toggleSearch() {
  searchOpen.value = !searchOpen.value
  if (searchOpen.value) {
    await nextTick()
    searchInput.value?.focus()
  } else query.value = ''
}

function openTemplates() {
  templateChoice.value = draft.value.template
  dialog.value = 'template'
}

function useTemplate() {
  if (!preview.value) return
  draft.value.template = preview.value.name
  dialog.value = ''
}

function openMessage(item) {
  activeMessage.value = item
  dialog.value = 'message'
}

function addQuickReply(reply) {
  const message = draft.value.reply
  draft.value.reply = (message + (message ? ' ' : '') + reply).slice(0, 2000)
  dialog.value = ''
  nextTick(() => replyInput.value?.focus())
}

function runAction(name, target) {
  dialog.value = ''
  action(name, target)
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
  updateWindow()
  if (!canSend.value) return
  const current = draft.value
  const usesTemplate = !!current.template
  send({
    channel: 'WhatsApp',
    expected_endpoint: endpoint.value.name,
    template: current.template || null,
    operation: current.template ? 'Template' : 'Reply',
    content: current.template || current.attachment?.kind === 'audio' ? '' : current.reply,
    ...(current.template || !current.replyTo ? {} : { reply_to: current.replyTo.key }),
    ...(current.template || !current.attachment ? {} : { attachment: current.attachment.file }),
  }, () => {
    if (usesTemplate) current.template = ''
    else { current.reply = ''; current.replyTo = null; current.attachment = null }
  })
}

function sendOnEnter(event) {
  if (event.shiftKey || event.isComposing || event.keyCode === 229 || !canReply.value) return
  event.preventDefault()
  if (!sending.value) submit()
}
</script>

<template>
  <section class="channel-panel" aria-label="WhatsApp conversation">
    <header class="channel-header">
      <div class="channel-toolbar">
        <div class="channel-recipient">
          <span class="font-medium">{{ endpoint?.phone_e164 || 'Recipient unavailable' }}</span>
          <span v-if="endpoint" class="text-xs text-ink-gray-6" :class="{ 'text-ink-blue-link': windowOpen }">{{ windowOpen ? `Replies open until ${date(endpoint.reply_window_ends, true)}` : 'Reply window closed' }}</span>
        </div>
        <div class="channel-actions">
          <Button v-if="unread && !query && lastIncoming" variant="ghost" size="sm" @click="markRead">Mark {{ unread }} read</Button>
          <Button variant="ghost" size="sm" icon="lucide-search" aria-label="Search messages" title="Search messages" :aria-expanded="searchOpen" @click="toggleSearch" />
          <ChannelConsent channel="WhatsApp" :endpoint="endpoint" />
        </div>
      </div>
      <div v-if="searchOpen" class="wa-search">
        <TextInput ref="searchInput" class="min-w-0 flex-1" v-model="query" type="search" aria-label="Search WhatsApp history" placeholder="Search messages" @keydown.esc.stop="toggleSearch" />
        <Button variant="ghost" size="sm" icon="lucide-x" aria-label="Close search" @click="toggleSearch" />
      </div>
      <p v-if="problem" role="alert" class="channel-notice">{{ problem }}</p>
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
          <a v-if="item.media" :href="item.media.url" :download="item.media.filename" class="text-ink-blue-link underline">{{ item.media.filename }}</a>
          <p v-if="item.content !== item.media?.filename" class="whitespace-pre-wrap" :aria-label="item.reaction ? 'Reaction' : undefined">{{ item.content }}</p>
          <div class="flex flex-wrap items-center justify-end gap-1.5 text-xs text-ink-gray-6">
            <span>{{ date(item.creation, true) }}</span>
            <span v-if="delivery[item.state]" class="flex items-center gap-1" :class="{ 'text-ink-blue-5': item.state === 'Read' }" :title="delivery[item.state][0]">
              <Icon :name="delivery[item.state][1]" class="size-3.5" />
              <span class="sr-only">{{ delivery[item.state][0] }}</span>
            </span>
            <Button type="button" icon="lucide-ellipsis" size="sm" variant="ghost" aria-label="Message actions" title="Message actions" @click="openMessage(item)" />
          </div>
          <p v-if="['Unknown', 'Failed', 'Suppressed'].includes(item.state)" class="text-xs text-ink-gray-7">{{ item.reason }}</p>
        </article>
      </template>
    </div>
    <form class="wa-composer" @submit.prevent="submit">
      <div v-if="draft.template" class="wa-draft-context">
        <Icon name="lucide-file-text" class="size-4 shrink-0 text-ink-blue-link" />
        <span class="min-w-0 flex-1 truncate text-sm">{{ template?.title || 'Template unavailable' }}</span>
        <Button type="button" size="sm" variant="ghost" @click="openTemplates">Preview</Button>
        <Button type="button" size="sm" variant="ghost" icon="lucide-x" aria-label="Remove template" @click="draft.template = ''" />
      </div>
      <div v-else class="wa-reply-content">
        <div v-if="draft.replyTo" class="wa-draft-context">
          <Icon name="lucide-reply" class="size-4 shrink-0 text-ink-blue-link" />
          <span class="min-w-0 flex-1 truncate text-sm">{{ draft.replyTo.content }}</span>
          <Button type="button" size="sm" variant="ghost" icon="lucide-x" aria-label="Remove quoted message" @click="draft.replyTo = null" />
        </div>
        <div v-if="draft.attachment" class="wa-draft-context">
          <Icon name="lucide-paperclip" class="size-4 shrink-0 text-ink-blue-link" />
          <span class="min-w-0 flex-1 truncate text-sm">{{ draft.attachment.filename }}</span>
          <Button type="button" size="sm" variant="ghost" icon="lucide-x" :aria-label="`Remove ${draft.attachment.filename}`" @click="draft.attachment = null" />
        </div>
        <Textarea ref="replyInput" v-model="draft.reply" class="wa-reply" :rows="2" :disabled="!canReply || draft.attachment?.kind === 'audio'" :maxlength="draft.attachment ? 1024 : 2000" aria-label="WhatsApp reply" :placeholder="draft.attachment ? 'Add a caption…' : 'Write a reply…'" @keydown.enter="sendOnEnter" />
        <p v-if="replyHint" class="text-sm text-ink-gray-6" role="status">{{ replyHint }}</p>
      </div>
      <p v-if="draft.template && endpoint?.blocked_reason" class="text-sm text-ink-gray-6" role="status">{{ endpoint.blocked_reason }}</p>
      <div class="wa-compose-toolbar">
        <input ref="fileInput" type="file" class="hidden" accept="image/jpeg,image/png,application/pdf,video/mp4,audio/mp4,audio/mpeg,.m4a" @change="attach" />
        <Button v-if="canReply && !draft.template && !draft.attachment" type="button" size="sm" variant="ghost" icon="lucide-paperclip" aria-label="Attach file" title="Attach file" :loading="uploading" @click="fileInput?.click()" />
        <Button v-if="!draft.template" type="button" size="sm" :variant="!windowOpen && templateAllowed ? 'solid' : 'ghost'" icon-left="lucide-file-text" @click="openTemplates">{{ windowOpen ? 'Templates' : 'Choose template' }}</Button>
        <Button v-if="(canReply && !draft.template && !draft.attachment) || (boot.is_manager && boot.mode === 'Dummy')" type="button" size="sm" variant="ghost" icon="lucide-ellipsis" aria-label="Message tools" title="Message tools" @click="dialog = 'options'" />
        <Button v-if="windowOpen || draft.template" class="ml-auto" variant="solid" icon-left="lucide-send" type="submit" aria-label="Queue WhatsApp" :loading="sending" :disabled="!canSend">
          <span class="wa-send-long">Queue WhatsApp</span><span class="wa-send-short">Queue</span>
        </Button>
      </div>
    </form>
    <Dialog :open="!!dialog" :title="dialogTitles[dialog]" :size="['template', 'review', 'nativeTemplates'].includes(dialog) ? 'lg' : 'md'" @update:open="open => !open && (dialog = '')">
      <div v-if="dialog === 'template'" class="grid gap-3">
        <Button v-if="boot.provider_tools?.whatsapp_templates" type="button" size="sm" variant="ghost" class="w-fit" icon-left="lucide-file-text" @click="dialog = 'nativeTemplates'">Browse Frappe templates</Button>
        <Select v-model="templateChoice" aria-label="WhatsApp template" :options="[{ label: 'Choose an approved template', value: '' }, ...templates.map(row => ({ label: row.title, value: row.name }))]" />
        <div v-if="preview" class="wa-template-preview" aria-label="Template preview">
          <strong v-if="preview.header_text">{{ preview.header_text }}</strong>
          <p class="whitespace-pre-wrap">{{ previewText }}</p>
          <p v-if="preview.footer_text" class="text-xs text-ink-gray-6">{{ preview.footer_text }}</p>
          <p v-if="preview.quick_reply_buttons" class="text-xs text-ink-gray-6">{{ preview.quick_reply_buttons.split('\n').join(' · ') }}</p>
        </div>
      </div>
      <NativeWhatsAppTemplates v-else-if="dialog === 'nativeTemplates'" :accounts="boot.provider_tools?.whatsapp_accounts" />
      <div v-else-if="dialog === 'options'" class="wa-action-list">
        <template v-if="canReply && !draft.template && !draft.attachment">
          <h4 class="mb-1 text-sm font-medium text-ink-gray-6">Quick replies</h4>
          <Button v-for="reply in quickReplies" :key="reply" variant="ghost" @click="addQuickReply(reply)">{{ reply }}</Button>
        </template>
        <Button v-if="boot.is_manager && boot.mode === 'Dummy'" variant="ghost" @click="dialog = 'review'">Review templates</Button>
      </div>
      <WhatsAppTemplates v-else-if="dialog === 'review'" @changed="refreshTemplates" />
      <div v-else-if="dialog === 'message' && activeMessage" class="wa-action-list">
        <Button v-if="canRespondToMessage" variant="ghost" icon-left="lucide-reply" @click="quote(activeMessage)">Quote message</Button>
        <Button v-if="canRespondToMessage" variant="ghost" icon-left="lucide-smile-plus" @click="dialog = 'reaction'">React to message</Button>
        <Button variant="ghost" icon-left="lucide-copy" @click="copy(activeMessage.content); dialog = ''">Copy message</Button>
        <Button v-if="activeMessage.state === 'Queued'" variant="ghost" @click="runAction('cancel', activeMessage)">Cancel request</Button>
      </div>
      <div v-else-if="dialog === 'reaction' && canRespondToMessage" class="flex flex-wrap gap-2">
        <Button v-for="emoji in ['👍', '❤️', '😊', '🙏']" :key="emoji" :disabled="sending" variant="outline" @click="react(activeMessage, emoji)">{{ emoji }}</Button>
      </div>
      <template v-if="dialog === 'template'" #actions>
        <div class="flex justify-end">
          <Button variant="solid" :disabled="!preview" @click="useTemplate">Use template</Button>
        </div>
      </template>
    </Dialog>
  </section>
</template>
