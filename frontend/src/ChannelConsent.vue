<script setup>
import { computed, inject, ref } from 'vue'
import { Badge, Button, Icon } from 'frappe-ui'
import { call, date } from './api'
import { workspaceContext } from './leadWorkspace'

const props = defineProps({ channel: String, endpoint: Object, expanded: Boolean })
const emit = defineEmits(['edit'])
const { detail, action } = inject(workspaceContext)
const showHistory = ref(false)
const history = ref([])
const error = ref('')
const state = computed(() => props.endpoint?.consent_state || 'Pending verification')
const theme = computed(() => state.value === 'Granted' ? 'green' : ['Revoked', 'Suppressed'].includes(state.value) ? 'red' : 'amber')
const revoked = computed(() => state.value === 'Revoked')

function edit(mode) {
  emit('edit')
  action(mode, props.endpoint)
}

async function toggleHistory() {
  showHistory.value = !showHistory.value
  if (!showHistory.value) return
  try { history.value = await call('consent.history', { lead: detail.value.lead.name, channel: props.channel }) }
  catch (err) { error.value = err.message }
}
</script>

<template>
  <section class="channel-consent" :class="{ 'channel-consent-revoked': revoked, 'channel-consent-expanded': expanded }" :aria-label="`${channel} consent`">
    <component :is="expanded ? 'div' : 'details'">
      <component :is="expanded ? 'div' : 'summary'" class="flex flex-wrap items-center gap-2 text-sm" :class="{ 'cursor-pointer': !expanded }">
        <Icon :name="revoked ? 'lucide-shield-off' : 'lucide-shield-check'" class="size-4 shrink-0" />
        <span class="font-medium">Contact consent</span>
        <Badge :label="state" :theme="theme" />
        <span class="ml-auto">{{ endpoint?.phone_e164 || 'Recipient unavailable' }}</span>
      </component>
      <dl v-if="endpoint" class="mt-2 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
        <div><dt>Purpose</dt><dd>{{ endpoint.purpose }}</dd></div>
        <div><dt>Recipient verification</dt><dd>{{ endpoint.mapping_status === 'Verified' ? 'Verified' : 'Pending' }}<span v-if="endpoint.verified_at"> · {{ date(endpoint.verified_at, true) }}</span></dd></div>
        <div v-if="endpoint.verification_evidence" class="col-span-2"><dt>Verification evidence</dt><dd>{{ endpoint.verification_evidence }}<span v-if="endpoint.verified_by"> · {{ endpoint.verified_by }}</span></dd></div>
        <div v-if="endpoint.consent"><dt>Consent source</dt><dd>{{ endpoint.consent.consent_source || 'Recorded evidence' }}</dd></div>
        <div v-if="endpoint.consent"><dt>Last updated</dt><dd>{{ date(endpoint.consent.occurred_at, true) }} · {{ endpoint.consent.recorded_by }}</dd></div>
        <div v-if="endpoint.consent?.evidence" class="col-span-2"><dt>{{ revoked ? 'Revocation reason' : 'Recorded basis' }}</dt><dd>{{ endpoint.consent.evidence }}</dd></div>
      </dl>
      <div class="mt-2 flex flex-wrap gap-2">
        <Button v-if="endpoint?.mapping_status === 'Verified' && state !== 'Suppressed'" type="button" size="sm" variant="outline" @click="edit('consent')">{{ state === 'Granted' ? 'Revoke consent' : revoked ? 'Re-grant consent' : 'Record consent' }}</Button>
        <Button v-if="endpoint?.mapping_status === 'Review'" type="button" size="sm" variant="outline" @click="edit('verify_recipient')">Verify recipient</Button>
        <Button v-if="endpoint?.can_correct" type="button" size="sm" variant="ghost" @click="edit('correct_recipient')">Correct recipient</Button>
        <Button type="button" size="sm" variant="ghost" :aria-expanded="showHistory" @click="toggleHistory">{{ showHistory ? 'Hide consent history' : 'Consent history' }}</Button>
      </div>
      <div v-if="showHistory" class="mt-2 grid gap-2">
        <p v-if="error" role="alert">{{ error }}</p>
        <p v-else-if="!history.length" class="text-xs">No consent changes recorded.</p>
        <div v-for="row in history" :key="row.name" class="border-t border-outline-gray-2 pt-2 text-xs">
          <p class="font-medium">{{ row.action === 'Grant' ? 'Granted' : 'Revoked' }} · {{ row.phone_e164 }} · {{ date(row.occurred_at, true) }}</p>
          <p>{{ row.evidence }} · {{ row.consent_source || 'Recorded evidence' }} · {{ row.recorded_by }}</p>
        </div>
      </div>
    </component>
    <p v-if="revoked" class="mt-1 text-xs" role="status">Revoked {{ date(endpoint.consent?.occurred_at, true) }}. New {{ channel === 'Voice' ? 'calls' : 'messages' }} are blocked. Previous activity is available below.</p>
    <p v-else-if="endpoint?.blocked_reason" class="mt-1 text-xs">{{ endpoint.blocked_reason }}</p>
  </section>
</template>
