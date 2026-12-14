<script setup>
import { Badge } from 'frappe-ui'
import { date, tone } from './api'

defineProps({ data: Array })
</script>

<template>
<div class="mx-auto flex max-w-screen-xl flex-col gap-5">
  <header><h1 class="text-2xl font-semibold">Conversations</h1><p class="mt-1.5 text-ink-gray-6">Recent simulated WhatsApp and SMS requests.</p></header>
  <div class="workspace-table rounded-8 border border-outline-gray-2"><table v-if="data.length"><thead><tr><th>Applicant</th><th>Channel</th><th>Status</th><th>Time (IST)</th></tr></thead><tbody><tr v-for="item in data" :key="item.name"><td><a class="font-medium hover:underline" :href="`#/lead/${item.lead}`">{{ item.lead_name }}</a></td><td>{{ item.channel }}<div class="mt-1 max-w-72 truncate text-sm text-ink-gray-6">{{ item.content }}</div></td><td><Badge :label="item.state" :theme="tone(item.state)" /></td><td>{{ date(item.creation, true) }}</td></tr></tbody></table><div v-else class="px-4 py-12 text-center text-ink-gray-6">Open a lead to start a simulation.</div></div>
</div>
</template>
