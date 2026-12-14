<script setup>
import { computed, ref } from 'vue'
import { Avatar, Badge, Button, Checkbox, Dropdown, Icon } from 'frappe-ui'
import { date } from './api'

const props = defineProps({
  rows: Array, stages: Array, selected: Array, selectable: Boolean, busy: Boolean,
  moreByStage: Object, loadingLanes: Set,
})
const emit = defineEmits(['more', 'move', 'select'])
const markers = {
  New: { icon: 'lucide-circle-dashed', color: 'text-ink-gray-6' },
  Contacted: { icon: 'lucide-message-circle', color: 'text-ink-blue-5' },
  Interested: { icon: 'lucide-sparkles', color: 'text-ink-violet-6' },
  Application: { icon: 'lucide-file-pen-line', color: 'text-ink-amber-7' },
  'Application Submitted': { icon: 'lucide-file-check-2', color: 'text-ink-blue-6' },
  Admitted: { icon: 'lucide-circle-check', color: 'text-ink-green-8' },
  'Not interested': { icon: 'lucide-circle-minus', color: 'text-ink-gray-6' },
}
const dragging = ref(null)
const target = ref('')
const stageOf = row => row.uc_stage || 'New'
const markerFor = stage => markers[stage] || markers.New

const lanes = computed(() => {
  const grouped = new Map(props.stages.map(stage => [stage.value, []]))
  for (const row of props.rows) grouped.get(stageOf(row))?.push(row)
  return props.stages.map(stage => ({ ...stage, rows: grouped.get(stage.value) }))
})

function moveOptions(row) {
  return [{
    group: 'Move to stage',
    options: props.stages.filter(stage => stage.value !== stageOf(row)).map(stage => ({
      label: stage.label,
      icon: markerFor(stage.value).icon,
      onClick: () => emit('move', row, stage.value),
    })),
  }]
}

function startDrag(event, row) {
  if (props.busy) {
    event.preventDefault()
    return
  }
  dragging.value = row.name
  event.dataTransfer.effectAllowed = 'move'
  event.dataTransfer.setData('text/plain', row.name)
}

function canDrop(stage) {
  if (props.busy || !dragging.value) return false
  const row = props.rows.find(item => item.name === dragging.value)
  return row && stageOf(row) !== stage
}

function dragOver(event, stage) {
  if (!canDrop(stage)) return
  event.preventDefault()
  event.dataTransfer.dropEffect = 'move'
  target.value = stage
}

function dragLeave(event, stage) {
  if (target.value === stage && !event.currentTarget.contains(event.relatedTarget)) target.value = ''
}

function endDrag() {
  dragging.value = null
  target.value = ''
}

function drop(event, stage) {
  if (!canDrop(stage)) return
  event.preventDefault()
  const row = props.rows.find(item => item.name === dragging.value)
  endDrag()
  emit('move', row, stage)
}

function nearBottom(event, stage) {
  if (props.moreByStage?.[stage] == null || props.loadingLanes.has(stage)) return
  const lane = event.currentTarget
  if (lane.scrollHeight - lane.scrollTop - lane.clientHeight < 120) emit('more', stage)
}
</script>

<template>
  <div class="lead-pipeline" role="region" aria-label="Admissions pipeline" tabindex="0">
    <section v-for="(lane, index) in lanes" :key="lane.value" :aria-labelledby="'pipeline-stage-' + index"
      class="pipeline-lane" :class="{ 'pipeline-drop-target': target === lane.value }"
      @dragover="dragOver($event, lane.value)" @dragleave="dragLeave($event, lane.value)" @drop="drop($event, lane.value)">
      <header class="flex min-h-11 items-center gap-2 px-2.5">
        <Icon :name="markerFor(lane.value).icon" :class="markerFor(lane.value).color" class="size-4 shrink-0" />
        <h2 :id="'pipeline-stage-' + index" class="min-w-0 flex-1 break-words text-sm font-semibold">{{ lane.label }}</h2>
        <Badge :label="String(lane.rows.length) + (moreByStage?.[lane.value] != null ? '+' : '')" class="tabular-nums" />
      </header>

      <div class="pipeline-lane-list" :aria-busy="loadingLanes.has(lane.value)" @scroll.passive="nearBottom($event, lane.value)">
        <p v-if="!lane.rows.length" class="px-1 pt-2 text-xs text-ink-gray-6">No leads in this stage</p>
        <article v-for="row in lane.rows" :key="row.name" class="pipeline-card"
          :class="{ 'pipeline-card-selected': selected.includes(row.name), 'opacity-50': dragging === row.name }"
          :draggable="!busy" @dragstart="startDrag($event, row)" @dragend="endDrag">
          <div class="flex min-w-0 items-center gap-2">
            <span class="min-w-0 flex-1 truncate text-xs tabular-nums text-ink-gray-6" :title="row.name">{{ row.name.replace(/^CRM-LEAD-/, '') }}</span>
            <Checkbox v-if="selectable" :model-value="selected.includes(row.name)" :disabled="busy"
              :aria-label="'Select ' + row.lead_name" @update:model-value="value => emit('select', row.name, value)" />
            <Dropdown :options="moveOptions(row)" align="end" :disabled="busy">
              <template #trigger>
                <Button variant="ghost" size="xs" icon="lucide-ellipsis" :disabled="busy"
                  :aria-label="'Move ' + row.lead_name + ' to stage'" tooltip="Move to stage" />
              </template>
            </Dropdown>
          </div>

          <RouterLink :to="{ name: 'lead', params: { id: row.name } }" :draggable="false"
            class="w-fit max-w-full break-words text-base font-semibold leading-tight hover:underline">
            {{ row.lead_name }}
          </RouterLink>
          <p v-if="row.uc_programme" class="break-words text-sm leading-tight text-ink-gray-7">{{ row.uc_programme }}</p>

          <div v-if="row.uc_priority === 'High' || row.uc_next_follow_up || selectable" class="flex min-w-0 flex-wrap items-center gap-1.5">
            <Badge v-if="row.uc_priority === 'High'" theme="amber" label="High" title="High priority" />
            <span v-if="row.uc_next_follow_up" :title="'Next follow-up ' + date(row.uc_next_follow_up, true)"
              class="inline-flex min-w-0 items-center gap-1 text-xs text-ink-gray-6">
              <Icon name="lucide-calendar-clock" class="size-3.5 shrink-0" />
              <span class="sr-only">Next follow-up</span>{{ date(row.uc_next_follow_up, true) }}
            </span>
            <span v-if="selectable" class="ml-auto inline-flex shrink-0" :title="row.assigned_name || 'Unassigned'">
              <Avatar v-if="row.assigned_name" size="xs" :label="row.assigned_name" />
              <Icon v-else name="lucide-user-round" class="size-4 text-ink-gray-5" />
              <span class="sr-only">{{ row.assigned_name || 'Unassigned' }}</span>
            </span>
          </div>
        </article>
        <Button v-if="moreByStage?.[lane.value] != null" variant="ghost" size="sm" icon-left="lucide-chevrons-down"
          :aria-label="'Load more leads in ' + lane.label" :disabled="busy" :loading="loadingLanes.has(lane.value)"
          class="justify-self-start" @click="emit('more', lane.value)">Load more</Button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.lead-pipeline {
  @apply grid grid-flow-col gap-2.5 overflow-x-auto pb-2 lg:min-h-0 lg:flex-1;
  height: clamp(20rem, 56dvh, 34rem);
  grid-auto-columns: minmax(clamp(12.5rem, 62vw, 13.25rem), 1fr);
  scrollbar-width: thin;
  scrollbar-color: var(--outline-gray-3) transparent;
}
@media (min-width: 1024px) {
  .lead-pipeline { height: auto; }
}
.pipeline-lane {
  @apply flex min-h-0 min-w-0 flex-col rounded-6 border border-outline-gray-1 bg-surface-gray-1;
}
.pipeline-lane-list {
  @apply grid min-h-0 flex-1 content-start gap-2 overflow-y-auto px-2 pb-2;
  scrollbar-width: thin;
}
.pipeline-drop-target {
  @apply border-outline-blue-4 bg-surface-blue-1;
}
.pipeline-card {
  @apply grid min-w-0 content-start gap-1.5 rounded-6 border border-outline-gray-2 bg-surface-base px-2.5 pb-2.5 pt-1.5;
}
.pipeline-card[draggable="true"] { cursor: grab; }
.pipeline-card[draggable="true"]:active { cursor: grabbing; }
.pipeline-card:hover { @apply border-outline-gray-3; }
.pipeline-card-selected, .pipeline-card-selected:hover { @apply border-outline-blue-3 bg-surface-blue-1; }
</style>
