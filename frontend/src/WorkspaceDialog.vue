<script setup>
import { ref, watch } from 'vue'
import { Badge, Button, Checkbox, Dialog, FormControl, Select, Textarea, ErrorMessage } from 'frappe-ui'
import { tone } from './api'

const props = defineProps({ dialog: Object })
const emit = defineEmits(['close', 'saved'])
const values = ref({})
const error = ref('')
const busy = ref(false)
watch(() => props.dialog, next => {
  values.value = Object.fromEntries((next?.fields || []).map(f => [f.key, f.value ?? (f.type === 'checklist' ? [] : '')]))
  error.value = ''
}, { immediate: true })

function toggle(key, value, checked) {
  values.value[key] = checked ? [...new Set([...values.value[key], value])] : values.value[key].filter(x => x !== value)
}

async function save() {
  if (busy.value) return
  const missing = props.dialog.fields?.find(f => f.required && !String(values.value[f.key] ?? '').trim())
  if (missing) { error.value = `${missing.label} is required.`; return }
  busy.value = true
  error.value = ''
  try {
    await props.dialog.submit?.({ ...values.value })
    emit('saved')
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <Dialog :open="!!dialog" :title="dialog?.title" :dismissible="!busy" @update:open="open => !open && !busy && emit('close')">
    <form v-if="dialog" id="workspace-form" class="flex flex-col gap-4" @submit.prevent="save">
      <p v-if="dialog.message" class="text-base text-ink-gray-6">{{ dialog.message }}</p>
      <div v-if="dialog.preview" class="rounded-8 border border-outline-gray-2 bg-surface-gray-1 p-3 text-base">{{ dialog.preview.body }}</div>
      <div v-if="dialog.preview" class="max-h-56 overflow-auto rounded-8 border border-outline-gray-2">
        <div v-for="row in dialog.preview.items" :key="row.lead" class="flex items-start justify-between gap-3 border-b border-outline-gray-1 p-3 last:border-b-0">
          <div><div class="font-medium">{{ row.lead_name || row.lead }}</div><p class="mt-1 text-sm text-ink-gray-6">{{ row.decision_reason }}</p></div><Badge :label="row.eligibility_state" :theme="tone(row.eligibility_state)" />
        </div>
      </div>
      <div v-for="field in dialog.fields" :key="field.key" class="flex flex-col gap-2">
        <label v-if="['select', 'textarea', 'checklist'].includes(field.type)" :for="`dialog-${field.key}`" class="text-sm font-medium text-ink-gray-7">{{ field.label }}</label>
        <Select v-if="field.type === 'select'" :id="`dialog-${field.key}`" v-model="values[field.key]" :options="field.options" :placeholder="field.placeholder || 'Select an option'" />
        <Textarea v-else-if="field.type === 'textarea'" :id="`dialog-${field.key}`" v-model="values[field.key]" :rows="4" :maxlength="field.maxlength || 2000" />
        <div v-else-if="field.type === 'checklist'" :id="`dialog-${field.key}`" class="max-h-56 overflow-auto rounded-8 border border-outline-gray-2 p-3">
          <div v-for="option in field.options" :key="option.value" class="py-1.5"><Checkbox :model-value="values[field.key].includes(option.value)" :label="option.label" @update:model-value="checked => toggle(field.key, option.value, checked)" /></div>
        </div>
        <FormControl v-else v-model="values[field.key]" :label="field.label" :type="field.type || 'text'" :required="field.required" :placeholder="field.placeholder" :maxlength="field.maxlength || 160" />
      </div>
      <ErrorMessage :message="error" />
    </form>
    <template #actions>
      <Button variant="outline" :disabled="busy" @click="emit('close')">{{ dialog?.submit ? 'Cancel' : 'Close' }}</Button>
      <Button v-if="dialog?.submit" variant="solid" type="submit" form="workspace-form" :loading="busy">{{ dialog.action || 'Save' }}</Button>
    </template>
  </Dialog>
</template>
