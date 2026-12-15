<script setup>
import { computed, defineAsyncComponent, onUnmounted, provide, ref, toRef, watch } from 'vue'
import { Alert, Badge, Button, Icon, Spinner, TextInput } from 'frappe-ui'
import { call, date } from './api'
import { workspaceContext } from './leadWorkspace'

const WhatsAppPanel = defineAsyncComponent(() => import('./WhatsAppPanel.vue'))
const SmsPanel = defineAsyncComponent(() => import('./SmsPanel.vue'))
const props = defineProps({ boot: Object, sending: Boolean, revision: Number, lead: String, channel: String })
const emit = defineEmits(['select', 'action', 'send', 'templates', 'refresh', 'open-lead'])
const query = ref('')
const offset = ref(0)
const rows = ref([])
const more = ref(false)
const detail = ref(null)
const loading = ref(false)
const inboxError = ref('')
const threadError = ref('')
const selectedChannel = computed(() => props.channel === 'SMS' ? 'SMS' : 'WhatsApp')
let listRequest
let threadRequest
let timer

provide(workspaceContext, {
  detail, boot: toRef(props, 'boot'), sending: toRef(props, 'sending'),
  action: (name, target) => emit('action', name, target, detail.value.lead.name),
  send: (args, done) => emit('send', args, done, detail.value.lead.name),
  refreshTemplates: () => emit('templates'),
  refresh: () => emit('refresh', detail.value.lead.name),
})

async function loadList() {
  listRequest?.abort()
  const controller = new AbortController()
  listRequest = controller
  loading.value = true
  inboxError.value = ''
  try {
    const result = await call('whatsapp.inbox', { query: query.value.trim(), offset: offset.value }, false, { signal: controller.signal })
    if (!controller.signal.aborted) {
      rows.value = result.items
      more.value = result.has_more
    }
  } catch (error) {
    if (!controller.signal.aborted) inboxError.value = error.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

async function loadThread() {
  threadRequest?.abort()
  threadError.value = ''
  if (detail.value?.lead.name !== props.lead) detail.value = null
  if (!props.lead) return
  const controller = new AbortController()
  threadRequest = controller
  try {
    const result = await call('lead_detail', { name: props.lead }, false, { signal: controller.signal })
    if (!controller.signal.aborted) detail.value = result
  } catch (error) {
    if (controller.signal.aborted) return
    detail.value = null
    threadError.value = error.message
  }
}

watch([() => props.revision, offset], loadList, { immediate: true })
watch([() => props.revision, () => props.lead], loadThread, { immediate: true })
watch(query, () => {
  clearTimeout(timer)
  timer = setTimeout(() => {
    if (offset.value) offset.value = 0
    else loadList()
  }, 250)
})
onUnmounted(() => { clearTimeout(timer); listRequest?.abort(); threadRequest?.abort() })
</script>

<template>
  <div class="mx-auto grid max-w-screen-xl gap-4">
    <h1 class="text-2xl font-semibold">Conversations</h1>
    <div class="min-w-0 overflow-hidden rounded-12 border border-outline-gray-2 md:grid md:grid-cols-[minmax(15rem,20rem)_minmax(0,1fr)]">
      <section aria-label="Inbox" class="min-w-0 md:border-r md:border-outline-gray-2" :class="{ 'hidden md:block': lead }">
        <div class="border-b border-outline-gray-2 p-3">
          <TextInput v-model="query" type="search" aria-label="Find a conversation" placeholder="Applicant or programme" maxlength="120" />
        </div>
        <Alert v-if="inboxError" :title="inboxError" theme="red" class="m-3" role="alert" />
        <p v-else-if="loading && !rows.length" class="p-4 text-sm text-ink-gray-6" role="status">Loading inbox…</p>
        <p v-else-if="!rows.length" class="p-4 text-sm text-ink-gray-6">No conversations found.</p>
        <ul v-if="rows.length" class="max-h-[min(63dvh,45rem)] divide-y divide-outline-gray-1 overflow-y-auto">
          <li v-for="row in rows" :key="`${row.lead}:${row.channel}`">
            <Button variant="ghost" class="!h-auto w-full !justify-start !rounded-none !p-3 !text-left" :aria-current="lead === row.lead && selectedChannel === row.channel ? 'true' : undefined" :class="{ 'bg-surface-gray-2': lead === row.lead && selectedChannel === row.channel }" @click="emit('select', row)">
              <span class="grid w-full min-w-0 gap-1.5">
                <span class="flex items-center justify-between gap-2">
                  <span class="truncate font-semibold">{{ row.lead_name }}</span>
                  <time class="shrink-0 text-xs text-ink-gray-6">{{ date(row.creation) }}</time>
                </span>
                <span class="flex items-center gap-2 text-xs">
                  <Icon :name="row.channel === 'SMS' ? 'lucide-message-square' : 'lucide-messages-square'" class="size-3.5 shrink-0" />
                  <span class="min-w-0 flex-1 truncate text-ink-gray-6">{{ row.preview || row.channel }}</span>
                  <Badge v-if="row.unread" label="Unread" theme="blue" />
                </span>
              </span>
            </Button>
          </li>
        </ul>
        <div v-if="offset || more" class="flex justify-between border-t border-outline-gray-2 p-2">
          <Button size="sm" variant="ghost" :disabled="!offset || loading" @click="offset -= 35">Previous</Button>
          <Button size="sm" variant="ghost" :disabled="!more || loading" @click="offset += 35">Next</Button>
        </div>
      </section>
      <section v-if="lead" aria-label="Selected conversation" class="flex h-[max(29rem,70dvh)] min-h-0 min-w-0 flex-col">
        <header class="flex min-h-12 items-center gap-2 border-b border-outline-gray-2 px-3 py-2">
          <Button size="sm" variant="ghost" icon="lucide-arrow-left" aria-label="Back to inbox" class="md:hidden" @click="emit('select', null)" />
          <h2 class="min-w-0 flex-1 truncate font-semibold">{{ detail?.lead.lead_name || 'Conversation' }}</h2>
          <Button v-if="detail" size="sm" variant="ghost" icon-left="lucide-external-link" @click="emit('open-lead', { lead, panel: selectedChannel.toLowerCase() })">Open enquiry</Button>
        </header>
        <div class="min-h-0 grow overflow-hidden">
          <Alert v-if="threadError" :title="threadError" theme="red" class="m-3" role="alert" />
          <Spinner v-else-if="!detail" class="mx-auto mt-5 size-5" />
          <SmsPanel v-else-if="selectedChannel === 'SMS'" :key="lead + ':sms'" />
          <WhatsAppPanel v-else :key="lead + ':whatsapp'" />
        </div>
      </section>
      <div v-else class="hidden min-h-96 place-items-center text-sm text-ink-gray-6 md:grid">Select a conversation to read or reply.</div>
    </div>
  </div>
</template>
