<script setup>
import { computed, ref } from 'vue'
import { Badge, Button, Icon, Select } from 'frappe-ui'
import { date } from './api'

const props = defineProps({ items: Array, manager: Boolean })
const emit = defineEmits(['resolve'])
const filter = ref('all')
const filters = [
  { value: 'all', label: 'All reviews' },
  { value: 'Open', label: 'Open flags' },
  { value: 'Resolved', label: 'Resolved flags' },
]
const shown = computed(() => filter.value === 'all' ? props.items : props.items.filter(row => row.state === filter.value))
</script>

<template>
  <section class="performance-panel" aria-labelledby="performance-reviews-title">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h3 id="performance-reviews-title" class="text-lg font-semibold">{{ manager ? 'Review history' : 'Feedback from your manager' }}</h3>
      <Select v-if="items.length" v-model="filter" aria-label="Filter performance reviews" :options="filters" />
    </header>
    <p v-if="!shown.length" class="mt-5 rounded-8 bg-surface-gray-1 p-4 text-ink-gray-6">
      {{ items.length ? 'No reviews match this filter.' : manager ? 'No reviews recorded for this counsellor.' : 'No reviews have been shared with you.' }}
    </p>
    <div v-else class="mt-4 divide-y divide-outline-gray-2">
      <article v-for="row in shown" :key="row.name" class="grid gap-2 py-4 first:pt-0 last:pb-0">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div class="flex items-start gap-3">
            <span class="grid size-8 shrink-0 place-items-center rounded-8 bg-surface-gray-2">
              <Icon :name="row.kind === 'Flag' ? 'lucide-flag' : row.kind === 'Recognition' ? 'lucide-award' : 'lucide-message-square'" class="size-4" />
            </span>
            <div>
              <h4 class="break-words font-semibold">{{ row.title }}</h4>
              <p class="mt-1 text-sm text-ink-gray-6">{{ row.reviewer_name }} · {{ date(row.creation) }} · {{ row.category }}</p>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2">
            <Badge v-if="row.kind === 'Flag'" :label="row.state === 'Resolved' ? 'Resolved' : 'Open flag'" :theme="row.state === 'Resolved' ? 'green' : 'amber'" />
            <Badge v-else :label="row.kind" :theme="row.kind === 'Recognition' ? 'green' : 'blue'" />
            <Badge v-if="manager" :label="row.visibility === 'Shared' ? 'Shared with counsellor' : 'Managers only'" />
          </div>
        </div>
        <p class="whitespace-pre-wrap break-words text-base">{{ row.feedback }}</p>
        <p class="text-sm text-ink-gray-6">Review period {{ date(row.period_start) }} – {{ date(row.period_end) }}</p>
        <div v-if="row.resolved_at" class="rounded-8 bg-surface-gray-1 p-3 text-sm">
          <span class="font-medium">Resolved by {{ row.resolver_name }} · {{ date(row.resolved_at) }}</span>
          <p v-if="row.resolution" class="mt-1 whitespace-pre-wrap break-words">{{ row.resolution }}</p>
        </div>
        <Button v-if="manager && row.state === 'Open'" class="w-fit" variant="outline" size="sm" icon-left="lucide-check" @click="emit('resolve', row)">Resolve flag</Button>
      </article>
    </div>
  </section>
</template>
