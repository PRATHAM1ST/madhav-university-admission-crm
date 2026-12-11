<script setup>
import { computed, ref } from 'vue'
import { Badge, Button, Select } from 'frappe-ui'
import { call, tone } from './api'

const emit = defineEmits(['changed'])
const rows = ref([])
const current = ref('')
const status = ref('')
const busy = ref(false)
const record = computed(() => rows.value.find(row => row.name === current.value))

async function load() {
  busy.value = true
  try { rows.value = await call('whatsapp.templates_for_review') }
  catch (err) { status.value = err.message }
  finally { busy.value = false }
}

async function review(decision) {
  busy.value = true
  status.value = ''
  try {
    const result = await call('whatsapp.review_template', { name: current.value, decision }, true)
    status.value = `Provider status · ${result.status.toLowerCase()}`
    await load()
    emit('changed')
  } catch (err) { status.value = err.message }
  finally { busy.value = false }
}
</script>

<template>
  <details class="border-t border-outline-gray-1 pt-2" @toggle="$event.currentTarget.open && load()">
    <summary class="cursor-pointer text-sm font-medium">Template review</summary>
    <div class="mt-2 grid gap-2">
      <a class="text-sm text-teal-800 underline" href="/app/uc-template">Create and edit templates in Frappe</a>
      <Select v-model="current" aria-label="Template to review" :options="[{ label: 'Choose a revision', value: '' }, ...rows.map(row => ({ label: row.title, value: row.name }))]" />
      <div v-if="record" class="grid gap-1 rounded-8 bg-surface-gray-1 p-2">
        <div class="flex flex-wrap items-center justify-between gap-1"><span class="text-xs">{{ record.template_revision_key }} · {{ record.language }} · {{ record.category || 'UTILITY' }}</span><Badge :label="record.provider_status || record.approval_status" :theme="tone(record.approval_status)" /></div>
        <strong v-if="record.header_text">{{ record.header_text }}</strong>
        <p class="whitespace-pre-wrap">{{ record.body }}</p>
        <small v-if="record.footer_text">{{ record.footer_text }}</small>
        <p v-if="record.quick_reply_buttons" class="text-xs">Quick replies · {{ record.quick_reply_buttons.split('\n').join(' · ') }}</p>
      </div>
      <div v-if="record" class="flex flex-wrap gap-2">
        <a class="self-center text-sm text-teal-800 underline" :href="`/app/uc-template/${record.name}`">Edit revision</a>
        <template v-if="record.provider_status === 'PENDING'">
          <Button type="button" :disabled="busy" variant="outline" @click="review('Approved')">Sync approval</Button>
          <Button type="button" :disabled="busy" variant="outline" @click="review('Rejected')">Sync rejection</Button>
        </template>
        <Button v-else type="button" :disabled="busy" variant="outline" @click="review('Submit')">Submit for review</Button>
      </div>
      <p v-if="status" role="status" class="text-sm">{{ status }}</p>
    </div>
  </details>
</template>
