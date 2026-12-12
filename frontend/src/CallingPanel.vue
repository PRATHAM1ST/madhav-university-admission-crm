<script setup>
import { computed, inject, ref } from 'vue'
import { Badge, Button, Icon, Popover } from 'frappe-ui'
import ChannelConsent from './ChannelConsent.vue'
import { callDuration, date, tone } from './api'
import { workspaceContext } from './leadWorkspace'

const { detail, boot, action } = inject(workspaceContext)
const voice = computed(() => detail.value.endpoints.find(row => row.channel === 'Voice'))
const missedOnly = ref(false)
const history = computed(() => detail.value.calls.items.filter(row => !missedOnly.value || (row.direction === 'Incoming' && row.state === 'No Answer')))
</script>

<template>
  <section class="channel-panel" aria-label="Calling console and history">
    <header class="channel-header">
      <div class="channel-toolbar">
        <span class="font-medium">{{ voice?.phone_e164 || 'Recipient unavailable' }}</span>
        <div class="channel-actions">
          <ChannelConsent channel="Voice" :endpoint="voice" />
          <Popover align="end">
            <template #trigger>
              <Button variant="ghost" size="sm" icon="lucide-ellipsis" aria-label="Calling tools" title="Calling tools" />
            </template>
            <div class="grid gap-2 p-2 text-sm">
              <p class="text-ink-gray-6">Agent · {{ boot.full_name }}</p>
              <a v-if="boot.provider_tools?.exotel_settings" href="/app/crm-exotel-settings" class="hover:underline" target="_blank" rel="noopener">Frappe Exotel settings</a>
              <a v-if="boot.provider_tools?.telephony_agents" href="/app/crm-telephony-agent" class="hover:underline" target="_blank" rel="noopener">Telephony agents</a>
            </div>
          </Popover>
          <Button variant="solid" size="sm" icon-left="lucide-phone" :disabled="!voice || !!voice.blocked_reason" @click="action('call')">Simulate call</Button>
        </div>
      </div>
      <p v-if="voice?.blocked_reason" class="channel-notice" role="status">{{ voice.blocked_reason }}</p>
    </header>
    <div class="dock-body">
      <div v-if="detail.calls.native_logs?.length" class="mb-3">
        <h2 class="text-lg font-semibold">Frappe Exotel call logs</h2>
        <a v-for="record in detail.calls.native_logs" :key="record.name" class="dock-row hover:underline" :href="`/app/crm-call-log/${encodeURIComponent(record.name)}`" target="_blank" rel="noopener">
          <span>{{ record.type }} call <span class="block text-sm text-ink-gray-6">{{ date(record.start_time || record.creation, true) }} · {{ callDuration(record.duration) }}</span></span>
          <Badge :label="record.status" :theme="tone(record.status)" />
        </a>
      </div>
      <div class="flex flex-wrap items-center justify-between gap-2">
        <h2 class="text-lg font-semibold">Simulated call history</h2>
        <Button variant="outline" size="sm" :aria-pressed="missedOnly" @click="missedOnly = !missedOnly">{{ missedOnly ? 'Show all calls' : 'Missed calls' }}</Button>
      </div>
      <p v-if="!history.length" class="dock-empty mt-2">{{ missedOnly ? 'No missed incoming calls.' : 'No calls logged for this applicant.' }}</p>
      <Button variant="ghost" v-for="record in history" :key="record.id" class="workspace-content-button dock-row !h-auto w-full !justify-start text-left" @click="action('call', record)">
        <Icon :name="record.direction === 'Incoming' ? 'lucide-phone-incoming' : 'lucide-phone-outgoing'" class="size-4 shrink-0 text-ink-blue-5" />
        <span class="min-w-0 flex-1">{{ record.outcome || record.direction + ' call' }}<span class="block text-sm text-ink-gray-6">{{ date(record.creation, true) }} · {{ callDuration(record.duration) }}</span></span>
        <Badge :label="record.state === 'In Progress' ? 'Connected' : record.state" :theme="tone(record.state)" />
      </Button>
    </div>
  </section>
</template>
