<script setup>
import { Icon } from 'frappe-ui'
const workflow = [
  ['lucide-users', 'Capture the enquiry', 'Create a native CRM Lead with an applicant, programme and admission cycle.'],
  ['lucide-users-round', 'Distribute the intake', 'Managers can select leads and review their assignments before handing them to counsellors.'],
  ['lucide-shield-check', 'Record consent', 'Check each channel before contacting an applicant. An opt-out blocks queued outreach.'],
  ['lucide-messages-square', 'Have the conversation', 'Use approved templates, reply during an open WhatsApp window or start a call simulation.'],
  ['lucide-calendar-clock', 'Plan the follow-up', 'Save a call outcome and notes, then schedule a callback if needed.'],
  ['lucide-circle-alert', 'Review uncertain outcomes', 'A simulated timeout stays open for reconciliation. A receipt updates the original request.'],
]
</script>

<template>
<div class="mx-auto flex max-w-screen-lg flex-col gap-5">
  <h1 class="text-2xl font-semibold">Admissions workflow</h1><section class="divide-y divide-outline-gray-2 overflow-hidden rounded-8 border border-outline-gray-2"><div v-for="[icon, label, description] in workflow" :key="label" class="flex gap-3 p-4"><div class="grid size-8 shrink-0 place-items-center rounded-8 bg-surface-gray-2"><Icon :name="icon" class="size-4" /></div><div><h2 class="font-semibold">{{ label }}</h2><p class="mt-1.5 text-ink-gray-6">{{ description }}</p></div></div></section>
</div>
</template>
