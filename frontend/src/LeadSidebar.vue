<script setup>
import { computed, inject, ref } from 'vue'
import { Button, Icon, Select } from 'frappe-ui'
import { date, plain } from './api'
import { workspaceContext } from './leadWorkspace'

const { detail, boot, action, update } = inject(workspaceContext)
const lead = computed(() => detail.value.lead)
const showAllTasks = ref(false)
const showAllNotes = ref(false)
const tasks = computed(() => showAllTasks.value ? detail.value.tasks : detail.value.tasks.slice(0, 3))
const notes = computed(() => showAllNotes.value ? detail.value.notes : detail.value.notes.slice(0, 3))
</script>

<template>
  <aside class="lead-overview" aria-label="Applicant overview">
    <section id="lead-applicant" class="lead-card" tabindex="-1" aria-labelledby="lead-applicant-title">
      <div class="lead-section-heading">
        <h2 id="lead-applicant-title">Applicant details</h2>
        <a :href="`/app/crm-lead/${lead.name}`" class="lead-text-link" aria-label="Open applicant in Frappe"><Icon name="lucide-external-link" class="size-3.5" /> Frappe</a>
      </div>
      <dl class="lead-facts">
        <div><dt>Phone</dt><dd>{{ lead.mobile_no || '—' }}</dd></div>
        <div><dt>Email</dt><dd>{{ lead.email || '—' }}</dd></div>
        <div><dt>City</dt><dd>{{ lead.uc_city || '—' }}</dd></div>
        <div><dt>Source</dt><dd>{{ lead.uc_source_label || '—' }}</dd></div>
      </dl>
      <div class="lead-field-grid">
        <label class="grid min-w-0 gap-1.5 text-sm">Admission stage<Select :model-value="lead.uc_stage" :options="boot.stages" @update:model-value="stage => update({ stage })" /></label>
        <label class="grid min-w-0 gap-1.5 text-sm">Priority<Select :model-value="lead.uc_priority" :options="['Normal', 'High']" @update:model-value="priority => update({ priority })" /></label>
      </div>
      <div class="mt-4 flex flex-wrap items-end justify-between gap-2">
        <div class="min-w-0 break-words"><div class="text-xs text-ink-gray-6">Assigned to</div><div class="mt-1 text-sm font-medium">{{ lead.assigned_name || lead.lead_owner || 'Unassigned' }}</div></div>
        <Button v-if="boot.is_manager" size="sm" variant="ghost" @click="action('reassign')">Reassign</Button>
      </div>
    </section>
    <section id="lead-tasks" class="lead-card" tabindex="-1" aria-labelledby="lead-tasks-title">
      <div class="lead-section-heading"><h2 id="lead-tasks-title">Follow-ups</h2><Button size="sm" variant="ghost" icon-left="lucide-plus" @click="action('note')">Schedule</Button></div>
      <p v-if="!tasks.length" class="lead-section-empty">No open follow-ups.</p>
      <div v-for="task in tasks" :key="task.name" class="dock-row">
        <div class="min-w-0 break-words text-sm">{{ plain(task.description) }}<p class="mt-1 text-xs text-ink-gray-6">{{ date(task.uc_due_at || task.date, true) }}</p></div>
        <Button class="shrink-0" variant="ghost" icon="lucide-check" aria-label="Mark follow-up done" @click="action('complete', task)" />
      </div>
      <Button v-if="detail.tasks.length > 3" size="sm" variant="ghost" class="mt-2" :aria-expanded="showAllTasks" @click="showAllTasks = !showAllTasks">{{ showAllTasks ? 'Show fewer' : `Show all ${detail.tasks.length} follow-ups` }}</Button>
    </section>
    <section id="lead-notes" class="lead-card" tabindex="-1" aria-labelledby="lead-notes-title">
      <div class="lead-section-heading"><h2 id="lead-notes-title">Notes</h2><Button size="sm" variant="ghost" icon-left="lucide-plus" @click="action('note')">Add note</Button></div>
      <p v-if="!notes.length" class="lead-section-empty">No notes yet.</p>
      <article v-for="note in notes" :key="note.name" class="border-b border-outline-gray-1 py-2.5 last:border-0">
        <p class="text-xs text-ink-gray-6"><template v-if="note.comment_by">{{ note.comment_by }} · </template>{{ date(note.creation, true) }}</p>
        <p class="mt-1 whitespace-pre-wrap break-words text-sm">{{ plain(note.content) }}</p>
      </article>
      <Button v-if="detail.notes.length > 3" size="sm" variant="ghost" class="mt-2" :aria-expanded="showAllNotes" @click="showAllNotes = !showAllNotes">{{ showAllNotes ? 'Show fewer' : `Show all ${detail.notes.length} notes` }}</Button>
    </section>
  </aside>
</template>
