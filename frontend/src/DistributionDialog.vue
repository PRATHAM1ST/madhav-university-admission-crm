<script setup>
import { computed, onMounted, ref } from 'vue'
import { Alert, Button, Dialog, Icon, Select, Spinner } from 'frappe-ui'
import { call } from './api'

const props = defineProps({ leads: { type: Array, required: true } })
const emit = defineEmits(['close', 'distributed'])
const methods = [
  { id: 'balanced', title: 'Balance caseloads', icon: 'lucide-scale', copy: 'Give new enquiries to the counsellors with the fewest active leads.' },
  { id: 'selective', title: 'Choose a counsellor', icon: 'lucide-user-round', copy: 'Assign all selected enquiries to one person.' },
  { id: 'designation', title: 'By designation', icon: 'lucide-briefcase', copy: 'Balance the batch within a designation.' },
]
const team = ref([])
const strategy = ref('balanced')
const counsellor = ref('')
const designation = ref('')
const busy = ref(false)
const loading = ref(true)
const error = ref('')
const review = ref(null)
const designations = computed(() => [...new Set(team.value.map(person => person.designation).filter(Boolean))].sort())
const canPreview = computed(() => team.value.length && (
  strategy.value === 'balanced' || (strategy.value === 'selective' ? counsellor.value : designation.value)
))
const moves = computed(() => review.value?.items.filter(row => row.previous !== row.assigned_to) || [])
const totals = computed(() => {
  const counts = new Map()
  for (const row of moves.value) {
    const entry = counts.get(row.assigned_to) || { label: row.counsellor_name, count: 0 }
    entry.count += 1
    counts.set(row.assigned_to, entry)
  }
  return [...counts.values()]
})

onMounted(async () => {
  try { team.value = await call('assignments.intake_team') }
  catch (err) { error.value = err.message }
  finally { loading.value = false }
})

async function advance() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  const args = { leads: props.leads, strategy: strategy.value, counsellor: counsellor.value, designation: designation.value }
  try {
    if (review.value) {
      const result = await call('assignments.distribute', { ...args, preview_hash: review.value.preview_hash }, true)
      emit('distributed', result.assigned)
    } else {
      review.value = await call('assignments.preview', args, true)
    }
  } catch (err) {
    error.value = err.message
    review.value = null
  } finally { busy.value = false }
}
</script>

<template>
  <Dialog :open="true" size="2xl" title="Distribute leads" :dismissible="!busy" :show-close-button="!busy" @update:open="open => !open && emit('close')">
    <form id="distribution-form" class="flex flex-col gap-4" @submit.prevent="advance">
      <p class="text-ink-gray-6">{{ leads.length }} selected · Open admissions follow-ups move with each lead.</p>
      <Alert v-if="error" :title="error" theme="red" />
      <Spinner v-if="loading" class="size-5" />
      <p v-else-if="!team.length" class="rounded-8 bg-surface-gray-2 p-4 text-ink-gray-6">There are no active admissions counsellors.</p>
      <fieldset v-else-if="!review" class="flex flex-col gap-2" :disabled="busy">
        <legend class="mb-2 font-medium">Distribution method</legend>
        <label v-for="method in methods" :key="method.id" class="choice-row" :class="{ 'choice-selected': strategy === method.id }">
          <input v-model="strategy" name="distribution-method" type="radio" :value="method.id" />
          <Icon :name="method.icon" class="mt-0.5 size-4 shrink-0" />
          <span><span class="block font-medium">{{ method.title }}</span><span class="mt-1 block text-sm text-ink-gray-6">{{ method.copy }}</span></span>
        </label>
        <label v-if="strategy === 'selective'" class="mt-2 grid gap-2 font-medium">
          Counsellor
          <Select v-model="counsellor" :options="[{ value: '', label: 'Choose a counsellor' }, ...team.map(person => ({
            value: person.name, label: `${person.full_name} · ${person.workload} active${person.designation ? ' · ' + person.designation : ''}`,
          }))]" />
        </label>
        <label v-if="strategy === 'designation'" class="mt-2 grid gap-2 font-medium">
          Designation
          <Select v-model="designation" :options="[{ value: '', label: 'Choose a designation' }, ...designations]" />
          <span v-if="!designations.length" class="text-sm font-normal text-ink-gray-6">Add an admissions designation on counsellor User records in Frappe Desk.</span>
        </label>
      </fieldset>
      <section v-else aria-label="Assignment preview" class="grid gap-3">
        <div v-if="totals.length" class="flex flex-wrap gap-2">
          <div v-for="entry in totals" :key="entry.label" class="rounded-8 border border-outline-gray-2 bg-surface-gray-1 px-3 py-2"><span class="font-semibold">{{ entry.count }}</span> to {{ entry.label }}</div>
        </div>
        <p v-else class="rounded-8 bg-surface-gray-2 p-3 text-ink-gray-6">The selected leads already have these assignments.</p>
        <div class="max-h-64 divide-y divide-outline-gray-1 overflow-auto rounded-8 border border-outline-gray-2">
          <div v-for="row in review.items" :key="row.name" class="flex flex-wrap items-center justify-between gap-2 p-3">
            <div><p class="font-medium">{{ row.lead_name }}</p><p class="text-sm text-ink-gray-6">{{ row.programme }}</p></div>
            <span class="text-sm">{{ row.counsellor_name }}<span v-if="row.previous === row.assigned_to" class="text-ink-gray-6"> · Current owner</span></span>
          </div>
        </div>
      </section>
    </form>
    <template #actions>
      <div class="flex flex-wrap justify-end gap-2">
        <Button variant="outline" :disabled="busy" @click="review ? review = null : emit('close')">{{ review ? 'Back' : 'Cancel' }}</Button>
        <Button variant="solid" type="submit" form="distribution-form" :disabled="review ? !moves.length : !canPreview" :loading="busy">
          {{ review ? `Assign ${moves.length} ${moves.length === 1 ? 'lead' : 'leads'}` : 'Preview distribution' }}
        </Button>
      </div>
    </template>
  </Dialog>
</template>
