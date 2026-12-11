<script setup>
import { computed, inject, ref } from 'vue'
import { Badge, Button, Icon } from 'frappe-ui'
import ChannelConsent from './ChannelConsent.vue'
import { callDuration, date, tone } from './api'
import { workspaceContext } from './leadWorkspace'

const { detail, boot, action } = inject(workspaceContext)
const voice = computed(() => detail.value.endpoints.find(row => row.channel === 'Voice'))
const missedOnly = ref(false)
const history = computed(() => detail.value.calls.items.filter(row => !missedOnly.value || (row.direction === 'Incoming' && row.state === 'No Answer')))
</script>

<template>
  <section class="dock-body h-full" aria-label="Calling console and history">
    <div class="mb-3 grid gap-2 rounded-8 border border-teal-100 bg-teal-50 p-3">
      <div class="flex flex-wrap justify-between gap-2">
        <div><h2 class="font-semibold">Call applicant</h2><p class="mt-1 text-sm text-ink-gray-7">{{ detail.lead.lead_name }} · {{ voice?.phone_e164 || detail.lead.mobile_no }}</p></div>
        <Button variant="solid" icon-left="lucide-phone" :disabled="!voice || !!voice.blocked_reason" @click="action('call')">Simulate call</Button>
      </div>
      <div class="flex flex-wrap justify-between gap-2 text-sm text-ink-gray-7"><span>{{ boot.full_name }}</span><span>Exotel voice simulator</span></div>
    </div>
    <ChannelConsent channel="Voice" :endpoint="voice" />
    <div class="mt-3 flex flex-wrap items-center justify-between gap-2">
      <h2 class="text-lg font-semibold">Call history</h2>
      <Button variant="outline" size="sm" :aria-pressed="missedOnly" @click="missedOnly = !missedOnly">{{ missedOnly ? 'Show all calls' : 'Missed calls' }}</Button>
    </div>
    <p v-if="!history.length" class="dock-empty mt-2">{{ missedOnly ? 'No missed incoming calls.' : 'No calls logged for this applicant.' }}</p>
    <button v-for="record in history" :key="record.id" class="dock-row w-full text-left hover:bg-surface-gray-1" @click="action('call', record)">
      <Icon :name="record.direction === 'Incoming' ? 'lucide-phone-incoming' : 'lucide-phone-outgoing'" class="size-4 shrink-0 text-teal-700" />
      <span class="min-w-0 flex-1">{{ record.outcome || record.direction + ' call' }}<span class="block text-sm text-ink-gray-6">{{ date(record.creation, true) }} · {{ callDuration(record.duration) }}</span></span>
      <Badge :label="record.state === 'In Progress' ? 'Connected' : record.state" :theme="tone(record.state)" />
    </button>
  </section>
</template>
