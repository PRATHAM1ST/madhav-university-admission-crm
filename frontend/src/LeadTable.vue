<script setup>
import { Avatar, Badge, Button, Checkbox } from 'frappe-ui'
import { date, tone } from './api'

defineProps({ rows: Array, user: String, selectable: Boolean, selected: { type: Array, default: () => [] } })
const emit = defineEmits(['select'])
const openLead = name => { location.hash = `/lead/${name}` }
</script>

<template>
  <div class="space-y-0 divide-y divide-outline-gray-1 md:hidden">
    <div v-for="row in rows" :key="row.name" class="flex items-start gap-3 px-3 py-3" :class="{ 'bg-surface-gray-1': selected.includes(row.name) }">
      <Checkbox v-if="selectable" class="mt-1 size-4" :aria-label="`Select ${row.lead_name}`" :model-value="selected.includes(row.name)" @update:model-value="checked => emit('select', row.name, checked)" />
      <a :href="`#/lead/${row.name}`" class="flex min-w-0 flex-1 items-start gap-3">
      <Avatar :label="row.lead_name" size="sm" />
      <span class="min-w-0 flex-1">
        <span class="block font-medium">{{ row.lead_name }}</span>
        <span class="mt-1 block break-words text-sm text-ink-gray-6">{{ row.uc_programme || 'Programme unset' }}</span>
        <span v-if="row.uc_next_follow_up" class="mt-1 block text-sm text-ink-gray-6">{{ date(row.uc_next_follow_up, true) }}</span>
        <span v-if="selectable" class="mt-1 block text-sm text-ink-gray-6">{{ row.assigned_name || 'Unassigned' }}</span>
      </span>
      <Badge :label="row.uc_stage || 'New'" :theme="tone(row.uc_stage)" />
      </a>
    </div>
  </div>
  <div class="workspace-table hidden md:block">
    <table>
      <thead>
        <tr><th v-if="selectable" class="w-10"><span class="sr-only">Select lead</span></th><th>Applicant</th><th>Stage</th><th>Source</th><th>Next follow-up</th><th>Assigned to</th><th><span class="sr-only">Open enquiry</span></th></tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="row.name" :class="{ 'bg-surface-gray-1': selected.includes(row.name) }">
          <td v-if="selectable"><Checkbox class="size-4" :aria-label="`Select ${row.lead_name}`" :model-value="selected.includes(row.name)" @update:model-value="checked => emit('select', row.name, checked)" /></td>
          <td>
            <a :href="`#/lead/${row.name}`" class="inline-flex min-w-44 items-center gap-3">
              <Avatar :label="row.lead_name" size="sm" />
              <span><span class="block font-medium text-ink-gray-9">{{ row.lead_name }}</span><span class="mt-1 block text-sm text-ink-gray-6">{{ row.uc_programme || 'Programme unset' }}</span></span>
            </a>
          </td>
          <td><Badge :label="row.uc_stage || 'New'" :theme="tone(row.uc_stage)" /></td>
          <td>{{ row.uc_source_label || 'Manual enquiry' }}<span v-if="row.uc_city" class="mt-1 block text-sm text-ink-gray-6">{{ row.uc_city }}</span></td>
          <td>{{ date(row.uc_next_follow_up, true) }}</td>
          <td class="text-ink-gray-6">{{ row.lead_owner === user ? 'You' : row.assigned_name || row.lead_owner || 'Unassigned' }}</td>
          <td><Button variant="ghost" icon="lucide-chevron-right" :aria-label="`Open ${row.lead_name}`" @click="openLead(row.name)" /></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
