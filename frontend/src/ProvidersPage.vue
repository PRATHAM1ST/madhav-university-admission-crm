<script setup>
import { Badge, Button } from 'frappe-ui'
import { date } from './api'

defineProps({ data: Array })
const emit = defineEmits(['toggle'])
</script>

<template>
<div class="mx-auto flex max-w-screen-xl flex-col gap-5">
  <header><h1 class="text-2xl font-semibold">Providers & costs</h1><p class="mt-1.5 text-ink-gray-6">Dummy provider status and queue health. Live billing is unavailable.</p></header>
  <div class="grid gap-4 md:grid-cols-3"><section v-for="item in data" :key="item.name" class="rounded-8 border border-outline-gray-2 p-4"><div class="flex items-center justify-between gap-2"><h2 class="text-lg font-semibold">{{ item.channel }}</h2><Badge :label="item.enabled ? 'Enabled' : 'Paused'" :theme="item.enabled ? 'green' : 'amber'" /></div><div class="my-4 grid grid-cols-3 gap-2 border-y border-outline-gray-2 py-4"><div v-for="[label, count] in [['Queued', item.queued], ['Uncertain', item.unknown], ['Failed', item.failed]]" :key="label"><div class="text-xl font-semibold">{{ count }}</div><div class="text-sm text-ink-gray-6">{{ label }}</div></div></div><p class="mb-3 text-sm text-ink-gray-6">Oldest queued: {{ date(item.oldest_queued, true) }}</p><Button variant="outline" @click="emit('toggle', item)">{{ item.enabled ? 'Pause' : 'Enable' }}</Button></section></div>
</div>
</template>
