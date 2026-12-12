<script setup>
import { ref, watch } from 'vue'
import { Alert, Button, Dialog, Icon } from 'frappe-ui'
import { call, date } from './api'

const props = defineProps({ revision: Number })
const emit = defineEmits(['open'])
const open = ref(false)
const data = ref({ unread: 0, items: [] })
const pending = ref(false)
const error = ref('')
let request = 0

async function refresh() {
  const current = ++request
  try {
    const result = await call('notifications.inbox')
    if (current === request) {
      data.value = result
      error.value = ''
    }
  } catch (err) {
    if (current === request) error.value = err.message
  }
}

watch(() => props.revision, refresh, { immediate: true })
watch(open, value => { if (value) refresh() })

function icon(title) {
  if (title.includes('campaign') || title.includes('Campaign')) return 'send'
  if (title.includes('call')) return 'phone'
  if (title.includes('follow-up') || title.includes('Follow-up')) return 'calendar-clock'
  if (title.includes('WhatsApp')) return 'message-circle'
  if (title.includes('assigned')) return 'user-plus'
  if (title.includes('consent') || title.includes('verification')) return 'shield-check'
  return 'circle-alert'
}

async function mark(item) {
  if (pending.value) return
  pending.value = true
  error.value = ''
  try {
    if (!item || !item.read) await call('notifications.mark_read', item ? { name: item.name } : {}, true)
    if (item) {
      const name = ({ 'CRM Lead': 'lead', ToDo: 'task', 'UC Campaign': 'campaign' })[item.document_type]
      if (name) emit('open', { name, params: { id: item.document_name } })
      open.value = false
    }
    await refresh()
  } catch (err) {
    await refresh()
    error.value = err.message
  } finally { pending.value = false }
}
</script>

<template>
  <div class="relative">
    <Button variant="ghost" icon="lucide-bell" :aria-label="`Notifications, ${data.unread} unread`" @click="open = true" />
    <span v-if="data.unread" aria-hidden="true" class="pointer-events-none absolute -right-1 -top-1 min-w-4 rounded-full bg-teal-800 px-1 text-center text-[10px] font-semibold leading-4 text-white">{{ data.unread > 99 ? '99+' : data.unread }}</span>
    <Dialog v-model:open="open" title="Notifications" size="lg">
      <div class="grid gap-3" :aria-busy="pending">
        <div class="flex items-center justify-between gap-3">
          <p role="status" class="text-sm text-ink-gray-6">{{ data.unread }} unread</p>
          <Button variant="outline" size="sm" :disabled="pending || !data.unread" @click="mark()">Mark all as read</Button>
        </div>
        <Alert v-if="error" :title="error" role="alert" theme="red" />
        <p v-if="!data.items.length && !error" class="rounded-8 border border-outline-gray-2 p-6 text-center text-sm text-ink-gray-6">You have no notifications.</p>
        <ul v-else class="max-h-[58dvh] divide-y divide-outline-gray-1 overflow-auto rounded-8 border border-outline-gray-2">
          <li v-for="item in data.items" :key="item.name">
            <button type="button" class="flex w-full items-start gap-3 p-3 text-left hover:bg-surface-gray-1" :disabled="pending" @click="mark(item)">
              <Icon :name="`lucide-${icon(item.title)}`" class="mt-1 size-4 shrink-0 text-teal-800" />
              <span class="min-w-0 flex-1">
                <span class="block text-sm" :class="{ 'font-semibold': !item.read }">{{ item.title }}</span>
                <span class="mt-1 block text-xs text-ink-gray-6">{{ date(item.creation, true) }}</span>
              </span>
              <span class="mt-1 shrink-0 text-xs text-ink-gray-6">{{ item.read ? 'Read' : 'Unread' }}</span>
            </button>
          </li>
        </ul>
      </div>
    </Dialog>
  </div>
</template>
