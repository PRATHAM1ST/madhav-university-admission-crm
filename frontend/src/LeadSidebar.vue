<script setup>
import { computed, inject, ref } from 'vue'
import { Button, Select } from 'frappe-ui'
import { call, date, plain } from './api'
import { workspaceContext } from './leadWorkspace'

const { detail, boot, action, update } = inject(workspaceContext)
const lead = computed(() => detail.value.lead)
const showAllTasks = ref(false)
const showAllNotes = ref(false)
const tasks = computed(() => showAllTasks.value ? detail.value.tasks : detail.value.tasks.slice(0, 3))
const notes = computed(() => showAllNotes.value ? detail.value.notes : detail.value.notes.slice(0, 3))
const duplicates = ref(null)
const review = ref({})
const reviewStatus = ref('')
const checking = ref(false)
const showApplicantDetails = ref(false)
const applicantFacts = [
  ['Programme', 'uc_programme'], ['Intake', 'uc_cycle'], ['Campus', 'uc_campus'],
  ['Previous institution', 'uc_previous_institution'], ['Qualification', 'uc_qualification'],
  ['Academic background', 'uc_academic_background'], ['Academic score', 'uc_academic_score'],
  ['Alternate contact', 'uc_guardian_name'], ['Alternate contact role', 'uc_guardian_role'],
  ['Alternate contact phone', 'uc_guardian_phone'], ['Preferred channel', 'uc_contact_preference'],
  ['Documents', 'uc_document_status'], ['Next action', 'uc_next_action'], ['Closed enquiry reason', 'uc_lost_reason'],
]

async function checkDuplicates() {
  if (checking.value) return
  checking.value = true
  reviewStatus.value = ''
  try { duplicates.value = await call('lead_workspace.duplicates', { name: lead.value.name }) }
  catch (error) { reviewStatus.value = error.message }
  finally { checking.value = false }
}

async function reviewDuplicate(name) {
  if (checking.value || !review.value[name]) return
  checking.value = true
  try {
    await call('lead_workspace.record_duplicate_review', { name: lead.value.name, other: name, outcome: review.value[name] }, true)
    reviewStatus.value = 'Review recorded in the lead audit.'
    delete review.value[name]
  } catch (error) { reviewStatus.value = error.message }
  finally { checking.value = false }
}
</script>

<template>
  <aside class="lead-overview" aria-label="Applicant overview">
    <section id="lead-applicant" class="lead-section" tabindex="-1" aria-labelledby="lead-applicant-title">
      <div class="lead-section-heading"><h2 id="lead-applicant-title">Applicant details</h2><Button size="sm" variant="ghost" @click="action('profile')">Edit details</Button></div>
      <dl class="lead-facts">
        <div><dt>Phone</dt><dd>{{ lead.mobile_no || '—' }}</dd></div>
        <div><dt>Email</dt><dd>{{ lead.email || '—' }}</dd></div>
        <div><dt>City</dt><dd>{{ lead.uc_city || '—' }}</dd></div>
        <div><dt>Source</dt><dd>{{ lead.uc_source_label || '—' }}</dd></div>
        <div><dt>Last contact</dt><dd>{{ date(lead.last_contact, true) }}</dd></div>
        <div><dt>Application status</dt><dd>{{ ({ Application: 'Started', 'Application Submitted': 'Submitted', Admitted: 'Admitted' })[lead.uc_stage] || '—' }}</dd></div>
      </dl>
      <div class="lead-field-grid">
        <label class="grid min-w-0 gap-1.5 text-sm">Admission stage<Select :model-value="lead.uc_stage" :options="boot.stages" @update:model-value="stage => update({ stage })" /></label>
        <label class="grid min-w-0 gap-1.5 text-sm">Priority<Select :model-value="lead.uc_priority" :options="['Normal', 'High']" @update:model-value="priority => update({ priority })" /></label>
      </div>
      <div class="mt-3 border-t border-outline-gray-1 pt-2">
        <Button variant="ghost" size="sm" icon-left="lucide-list" :aria-expanded="showApplicantDetails" @click="showApplicantDetails = !showApplicantDetails">More applicant details</Button>
        <dl v-if="showApplicantDetails" class="lead-facts mt-3">
          <div v-for="[label, field] in applicantFacts" :key="field"><dt>{{ label }}</dt><dd>{{ lead[field] || '—' }}</dd></div>
          <div><dt>Scholarship interest</dt><dd>{{ lead.uc_scholarship_interest ? 'Yes' : '—' }}</dd></div>
        </dl>
      </div>
      <div class="mt-3 border-t border-outline-gray-1 pt-2">
        <Button size="sm" variant="ghost" :loading="checking" @click="checkDuplicates">Check for duplicate enquiries</Button>
        <p v-if="duplicates?.length === 0" class="mt-2 text-sm text-ink-gray-6">No accessible enquiries match.</p>
        <div v-for="item in duplicates || []" :key="item.name" class="grid gap-1 py-2 text-sm">
          <RouterLink :to="{ name: 'lead', params: { id: item.name } }" class="font-medium underline">{{ item.lead_name }}</RouterLink>
          <p class="text-xs text-ink-gray-6">{{ item.reason }} · {{ item.uc_programme }} {{ item.uc_cycle }}</p>
          <div v-if="boot.is_manager" class="flex gap-1">
            <Select v-model="review[item.name]" :aria-label="'Review match for ' + item.lead_name" size="sm" class="min-w-0"
              placeholder="Review match" :options="['Separate applicants', 'Duplicate enquiry']" />
            <Button size="sm" :disabled="checking || !review[item.name]" @click="reviewDuplicate(item.name)">Save</Button>
          </div>
        </div>
        <p v-if="reviewStatus" role="status" class="mt-2 text-sm">{{ reviewStatus }}</p>
      </div>
      <div class="mt-4 flex flex-wrap items-end justify-between gap-2">
        <div class="min-w-0 break-words"><div class="text-xs text-ink-gray-6">Assigned to</div><div class="mt-1 text-sm font-medium">{{ lead.assigned_name || lead.lead_owner || 'Unassigned' }}</div></div>
        <Button v-if="boot.is_manager" size="sm" variant="ghost" @click="action('reassign')">Reassign</Button>
      </div>
    </section>
    <section id="lead-tasks" class="lead-section" tabindex="-1" aria-labelledby="lead-tasks-title">
      <div class="lead-section-heading"><h2 id="lead-tasks-title">Follow-ups</h2><Button size="sm" variant="ghost" icon-left="lucide-plus" @click="action('schedule')">Schedule</Button></div>
      <p v-if="!tasks.length" class="lead-section-empty">No open follow-ups.</p>
      <div v-for="task in tasks" :key="task.name" class="dock-row">
        <div class="min-w-0 break-words text-sm"><RouterLink :to="{ name: 'task', params: { id: task.name } }" class="hover:underline">{{ plain(task.description) }}</RouterLink><p class="mt-1 text-xs text-ink-gray-6">{{ date(task.uc_due_at || task.date, true) }}</p></div>
        <Button class="shrink-0" variant="ghost" icon="lucide-check" aria-label="Mark follow-up done" @click="action('complete', task)" />
      </div>
      <Button v-if="detail.tasks.length > 3" size="sm" variant="ghost" class="mt-2" :aria-expanded="showAllTasks" @click="showAllTasks = !showAllTasks">{{ showAllTasks ? 'Show fewer' : `Show all ${detail.tasks.length} follow-ups` }}</Button>
    </section>
    <section id="lead-notes" class="lead-section" tabindex="-1" aria-labelledby="lead-notes-title">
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
