<script setup>
import { onMounted, ref } from 'vue'
import { Alert, Button, TextInput } from 'frappe-ui'
import { call, plain } from './api'

defineProps({ accounts: Boolean })
const search = ref('')
const items = ref([])
const offset = ref(0)
const hasMore = ref(false)
const busy = ref(false)
const error = ref('')

async function load(nextOffset = 0) {
  if (busy.value) return
  error.value = ''
  busy.value = true
  try {
    const result = await call('native.whatsapp_templates', { search: search.value, offset: nextOffset })
    items.value = result.items
    hasMore.value = result.has_more
    offset.value = nextOffset
  } catch (err) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}

onMounted(() => load())
</script>

<template>
  <div class="grid gap-3">
    <div class="flex flex-wrap gap-4 text-sm">
      <a href="/app/whatsapp-templates" class="underline" target="_blank" rel="noopener">Manage templates in Frappe</a>
      <a v-if="accounts" href="/app/whatsapp-account" class="underline" target="_blank" rel="noopener">WhatsApp accounts</a>
    </div>
    <form class="flex gap-2" @submit.prevent="load()">
      <TextInput v-model="search" class="min-w-0 flex-1" type="search" aria-label="Search Frappe templates" placeholder="Search by template name" maxlength="120" />
      <Button type="submit" variant="outline" :loading="busy">Search</Button>
    </form>
    <Alert v-if="error" :title="error" theme="red" />
    <p v-else-if="!items.length" class="text-sm text-ink-gray-6">{{ busy ? 'Loading Frappe templates…' : 'No approved Frappe templates found.' }}</p>
    <ul v-else class="max-h-[50dvh] divide-y divide-outline-gray-2 overflow-auto" :aria-busy="busy">
      <li v-for="item in items" :key="item.name" class="grid gap-1 py-3">
        <a :href="`/app/whatsapp-templates/${encodeURIComponent(item.name)}`" class="w-fit break-words font-medium hover:underline" target="_blank" rel="noopener">{{ item.template_name || item.name }}</a>
        <p class="text-xs text-ink-gray-6">{{ [item.category, item.language].filter(Boolean).join(' · ') }}</p>
        <p class="whitespace-pre-wrap break-words text-sm">{{ plain(item.template) }}</p>
        <p v-if="item.footer" class="break-words text-xs text-ink-gray-6">{{ plain(item.footer) }}</p>
      </li>
    </ul>
    <div v-if="offset || hasMore" class="flex justify-end gap-2">
      <Button variant="outline" :disabled="!offset || busy" @click="load(offset - 20)">Previous</Button>
      <Button variant="outline" :disabled="!hasMore || busy" @click="load(offset + 20)">Next</Button>
    </div>
  </div>
</template>
