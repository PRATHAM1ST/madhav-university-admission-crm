<script setup>
import { computed, onMounted, ref } from 'vue'
import { Alert, Badge, Button, Spinner, TextInput } from 'frappe-ui'
import { call } from './api'
import ApiPlayground from './ApiPlayground.vue'
import { bodyParameters, describeParameter, exampleText, formatParameterType } from './apiParameters'

const contract = ref(null)
const query = ref('')
const error = ref('')
const loading = ref(false)
const playground = ref(null)
const groups = computed(() => {
  const result = {}
  const needle = query.value.trim().toLowerCase()
  for (const [path, methods] of Object.entries(contract.value?.paths || {})) {
    for (const [method, operation] of Object.entries(methods)) {
      if (!`${path} ${operation.summary} ${operation.tags[0]}`.toLowerCase().includes(needle)) continue
      const section = operation.tags[0]
      const group = result[section] ||= []
      group.push({ path, method, ...operation })
    }
  }
  return result
})

function parameters(operation) {
  return [
    ...(operation.parameters || []).map(describeParameter),
    ...bodyParameters(operation.requestBody?.content?.['application/json']?.schema),
  ]
}

async function load() {
  loading.value = true
  error.value = ''
  try { contract.value = await call('developer.contract') }
  catch (problem) { error.value = problem.message }
  finally { loading.value = false }
}
onMounted(load)
</script>

<template>
  <div class="mx-auto grid max-w-screen-lg gap-5">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="text-2xl font-semibold">Developer reference</h1>
      <Badge v-if="contract" :label="`API ${contract.info.version}`" />
    </header>
    <section aria-labelledby="developer-auth" class="grid gap-2 rounded-8 border border-outline-gray-2 p-4 text-sm">
      <h2 id="developer-auth" class="text-base font-semibold">Workspace requests</h2>
      <p>Open the playground on any operation to send a request with your current Frappe session. It includes the page’s CSRF token automatically. JSON RPC results are usually returned in <code>message</code>.</p>
      <p>Communication requests enter the local simulation queue. Check the request state before treating a message as delivered or a call as connected.</p>
    </section>
    <Alert v-if="error" :title="error" theme="red" role="alert" />
    <Button v-if="error" class="w-fit" variant="outline" @click="load">Retry</Button>
    <Spinner v-if="loading" class="size-5" />
    <template v-if="contract">
      <TextInput v-model="query" type="search" aria-label="Filter API operations" placeholder="Find a method or operation" />
      <p v-if="!Object.keys(groups).length" class="text-sm text-ink-gray-6">No matching operations.</p>
      <section v-for="(operations, tag) in groups" :key="tag" class="grid gap-2">
        <h2 class="text-base font-semibold">{{ tag }}</h2>
        <details v-for="operation in operations" :key="operation.operationId" class="rounded-8 border border-outline-gray-2 px-3 py-2.5 text-sm">
          <summary class="cursor-pointer leading-7">
            <Badge :label="operation.method.toUpperCase()" :theme="operation.method === 'post' ? 'amber' : 'blue'" />
            <code class="ml-2 break-all">{{ operation.path.split('university_communications.')[1] }}</code>
          </summary>
          <div class="grid gap-2 pt-2">
            <p>{{ operation.summary }}.</p>
            <p class="text-ink-gray-6">{{ operation.description }}</p>
            <Button class="w-fit" size="sm" variant="outline" icon-left="lucide-play" @click="playground = operation">Try this endpoint</Button>
            <div v-if="parameters(operation).length" class="workspace-table">
              <table>
                <thead><tr><th>Parameter</th><th>Location</th><th>Type</th><th>Requirement</th><th>Example</th></tr></thead>
                <tbody>
                  <tr v-for="parameter in parameters(operation)" :key="parameter.name">
                    <td class="whitespace-normal align-top">
                      <code>{{ parameter.name }}</code>
                      <p v-if="parameter.description" class="mt-1 min-w-36 max-w-xs text-xs text-ink-gray-6">{{ parameter.description }}</p>
                    </td>
                    <td>{{ parameter.in }}</td>
                    <td>{{ formatParameterType(parameter.schema) }}</td>
                    <td>{{ parameter.required ? 'Required' : 'Optional' }}</td>
                    <td><code v-if="parameter.example !== undefined" class="block max-w-52 whitespace-normal break-all text-xs">{{ exampleText(parameter.example) }}</code></td>
                  </tr>
                </tbody>
              </table>
            </div>
            <details v-if="Object.keys(operation['x-request-example'] || {}).length" class="text-sm">
              <summary class="cursor-pointer">Example request parameters</summary>
              <pre class="mt-2 max-h-60 overflow-auto rounded-6 bg-surface-gray-1 p-3 text-xs">{{ JSON.stringify(operation['x-request-example'], null, 2) }}</pre>
            </details>
          </div>
        </details>
      </section>
    </template>
    <ApiPlayground v-if="playground" :key="playground.operationId" :operation="playground" @close="playground = null" />
  </div>
</template>
