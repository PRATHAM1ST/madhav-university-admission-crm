<script setup>
import { computed, onMounted, ref } from 'vue'
import { Alert, Button, Dialog, Icon, Select, Spinner } from 'frappe-ui'
import { call } from './api'

const props = defineProps({ leads: { type: Array, required: true } })
const emit = defineEmits(['close', 'distributed'])
const methods = [
  { id: 'balanced', title: 'Balance caseloads', icon: 'lucide-scale', copy: 'Give new enquiries to the counsellors with the fewest active leads.' },
  { id: 'round_robin', title: 'Round robin', icon: 'lucide-repeat-2', copy: 'Rotate through available counsellors and continue from the last confirmed batch.' },
  { id: 'programme', title: 'Match by programme', icon: 'lucide-graduation-cap', copy: 'Balance caseloads among available counsellors who cover each enquiry’s programme.' },
  { id: 'selective', title: 'Choose a counsellor', icon: 'lucide-user-round', copy: 'Assign selected enquiries to one person. Managers can choose an unavailable counsellor.' },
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
const canPreview = computed(() => !!team.value.length
  && (strategy.value !== 'selective' || !!counsellor.value)
  && (strategy.value !== 'designation' || !!designation.value))
const moves = computed(() => review.value?.items.filter(row => row.previous !== row.assigned_to) || [])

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
            value: person.name, label: `${person.full_name} · ${person.workload} active${person.available ? '' : ' · Unavailable'}`,
          }))]" />
        </label>
        <label v-if="strategy === 'designation'" class="mt-2 grid gap-2 font-medium">
          Designation
          <Select v-model="designation" :options="[{ value: '', label: 'Choose a designation' }, ...designations]" />
          <span v-if="!designations.length" class="text-sm font-normal text-ink-gray-6">Add an admissions designation on counsellor User records in Frappe Desk.</span>
        </label>
      </fieldset>
      <section v-else-if="review" aria-label="Assignment preview" class="grid max-h-[58vh] gap-4 overflow-auto pr-1">
        <div class="flex flex-wrap items-center gap-2 text-sm">
          <span class="rounded-8 border border-outline-gray-2 px-2 py-1"><strong>{{ moves.length }}</strong> reassigned</span>
          <span class="rounded-8 border border-outline-gray-2 px-2 py-1"><strong>{{ review.items.length - moves.length }}</strong> keep current owner</span>
          <span class="rounded-8 border border-outline-gray-2 px-2 py-1"><strong>{{ review.excluded.length }}</strong> excluded</span>
        </div>
        <div v-if="review.counsellors.length" class="overflow-x-auto rounded-8 border border-outline-gray-2">
          <table class="w-full text-left text-sm">
            <caption class="px-3 pb-2 pt-3 text-left text-base font-semibold">Eligible counsellors</caption>
            <thead class="bg-surface-gray-2 text-ink-gray-6">
              <tr>
                <th scope="col" class="px-3 py-2">Counsellor</th>
                <th scope="col" class="px-3 py-2 text-right">Current workload</th>
                <th scope="col" class="px-3 py-2 text-right">Projected workload</th>
              </tr>
            </thead>
            <tbody class="divide-y divide-outline-gray-1">
              <tr v-for="person in review.counsellors" :key="person.name">
                <th scope="row" class="px-3 py-2 font-medium">
                  {{ person.full_name || person.name }}
                  <span v-if="!person.available" class="block font-normal text-ink-gray-6">Unavailable · Manager override</span>
                  <span v-else-if="person.designation" class="block font-normal text-ink-gray-6">{{ person.designation }}</span>
                </th>
                <td class="px-3 py-2 text-right tabular-nums">{{ person.workload }}</td>
                <td class="px-3 py-2 text-right font-medium tabular-nums">{{ person.projected_workload }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <section v-if="review.items.length" class="grid gap-2">
          <h3 class="font-semibold">Proposed assignments</h3>
          <div class="divide-y divide-outline-gray-1 rounded-8 border border-outline-gray-2">
            <div v-for="row in review.items" :key="row.name" class="flex flex-wrap items-center justify-between gap-2 p-3">
              <div><p class="font-medium">{{ row.lead_name || row.name }}</p><p class="text-sm text-ink-gray-6">{{ row.programme }}</p></div>
              <div class="text-sm">
                <p>{{ row.counsellor_name || row.assigned_to }}</p>
                <p class="text-ink-gray-6">{{ row.previous === row.assigned_to ? 'Current owner' : row.previous_name ? `From ${row.previous_name}` : 'Previously unassigned' }}</p>
              </div>
            </div>
          </div>
        </section>
        <section v-if="review.excluded.length" class="grid gap-2">
          <h3 class="font-semibold">Excluded enquiries</h3>
          <ul class="divide-y divide-outline-gray-1 rounded-8 border border-outline-gray-2">
            <li v-for="row in review.excluded" :key="row.name" class="flex flex-wrap items-center justify-between gap-2 p-3">
              <span class="font-medium">{{ row.lead_name || row.name }}</span>
              <span class="text-sm text-ink-gray-6">{{ row.reason }}</span>
            </li>
          </ul>
        </section>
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
