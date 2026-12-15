<script setup>
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Alert, Badge, Button, Dialog, Select, Textarea, TextInput } from 'frappe-ui'
import { call, plain } from './api'
import { bodyParameters, describeParameter, exampleText, formatParameterType } from './apiParameters'
import ApiResponseCode from './ApiResponseCode.vue'

const props = defineProps({ operation: { type: Object, required: true } })
const emit = defineEmits(['close'])
const origin = location.origin
const method = props.operation.method.toUpperCase()
const queryParameters = (props.operation.parameters || []).filter(parameter => parameter.in === 'query').map(describeParameter)
const bodyMedia = props.operation.requestBody?.content?.['application/json']
const bodySchema = bodyMedia?.schema
const bodyFields = bodyParameters(bodySchema)
const sample = props.operation['x-request-example'] || {}
const leadParameter = method === 'GET' && queryParameters.find(parameter => parameter.name === 'lead'
  || (parameter.name === 'name' && props.operation.path.endsWith('.api.lead_detail')))
const visibleLeads = ref([])
const lookingUpLeads = ref(!!leadParameter)
const exampleBody = JSON.stringify(bodyMedia?.example || sample, null, 2)
const queryKeys = new Set(queryParameters.map(parameter => parameter.name))
const exampleExtraQuery = JSON.stringify(Object.fromEntries(Object.entries(sample).filter(([key]) => !queryKeys.has(key))), null, 2)
const queryValues = ref(exampleQuery())
const additionalQuery = ref(bodySchema ? '{}' : exampleExtraQuery)
const body = ref(exampleBody)
const busy = ref(false)
const error = ref('')
const response = ref(null)
const copyStatus = ref('')
let controller
const leadLookup = new AbortController()
let useLeadExample = true

const previewLimit = 100000
const responsePreview = computed(() => response.value?.text.slice(0, previewLimit) || '')
const requestURL = computed(() => {
  const url = new URL(props.operation.path, origin)
  const extra = parseObject(additionalQuery.value, 'Additional query parameters')
  for (const [key, value] of Object.entries(extra)) {
    url.searchParams.set(key, typeof value === 'string' ? value : JSON.stringify(value))
  }
  for (const parameter of queryParameters) {
    const value = queryValues.value[parameter.name]
    if (value != null && value !== '') {
      url.searchParams.set(parameter.name, parameter.structured ? encodeQueryValue(parameter, value) : value)
    }
  }
  return url
})
const displayedURL = computed(() => {
  try { return requestURL.value.pathname + requestURL.value.search }
  catch { return props.operation.path }
})

function exampleQuery() {
  const values = {}
  for (const parameter of queryParameters) {
    if (parameter === leadParameter) {
      if (visibleLeads.value.length) values[parameter.name] = visibleLeads.value[0].name
    } else if (Object.hasOwn(sample, parameter.name)) {
      values[parameter.name] = exampleText(sample[parameter.name])
    }
  }
  return values
}

async function loadLeadChoices() {
  if (!leadParameter) return
  try {
    const result = await call('list_leads', {}, false, { signal: leadLookup.signal })
    visibleLeads.value = result.items
    if (useLeadExample && visibleLeads.value.length) queryValues.value[leadParameter.name] = visibleLeads.value[0].name
  } catch { /* A lead can still be entered by ID if suggestions cannot be loaded. */ }
  finally { lookingUpLeads.value = false }
}

function changeQuery(parameter, value) {
  if (parameter === leadParameter) useLeadExample = false
  queryValues.value[parameter.name] = value
}

function selectOptions(parameter) {
  const options = parameter.schema.enum.filter(value => value !== '').map(value => ({
    label: exampleText(value), value: exampleText(value),
  }))
  return parameter.required ? options : [{ label: 'Any value', value: '' }, ...options]
}

function encodeQueryValue(parameter, text) {
  if (parameter.schema.type === 'object') return JSON.stringify(parseObject(text, parameter.name))
  try {
    const value = JSON.parse(text)
    if (Array.isArray(value)) return JSON.stringify(value)
  } catch { /* Invalid input is reported by the common message below. */ }
  throw new Error(`${parameter.name} must be a JSON array.`)
}

function parameterHint(parameter) {
  const type = `${formatParameterType(parameter.schema)} · ${parameter.required ? 'Required' : 'Optional'}`
  const choices = parameter.schema.enum?.filter(value => value !== '').map(exampleText)
  const leadHint = parameter === leadParameter && (lookingUpLeads.value
    ? 'Finding accessible leads…'
    : 'Choose a suggested lead or paste its ID.')
  return [type, parameter.description, leadHint, choices?.length ? `Values: ${choices.join(', ')}` : ''].filter(Boolean).join(' · ')
}

function parseObject(text, label) {
  let value
  try { value = JSON.parse(text) }
  catch { throw new Error(`${label} must contain valid JSON.`) }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error(`${label} must be a JSON object.`)
  return value
}

function reset(useExample = true) {
  useLeadExample = useExample
  queryValues.value = useExample ? exampleQuery() : {}
  additionalQuery.value = useExample && !bodySchema ? exampleExtraQuery : '{}'
  body.value = useExample ? exampleBody : '{}'
  response.value = null
  error.value = ''
  copyStatus.value = ''
}

function responseError(data) {
  if (!data) return ''
  try {
    const [entry] = typeof data._server_messages === 'string' ? JSON.parse(data._server_messages) : data._server_messages
    const message = (typeof entry === 'string' ? JSON.parse(entry) : entry)?.message
    if (typeof message === 'string') return plain(message)
  } catch { /* The server may omit this field or send an unexpected format. */ }
  return typeof data.message === 'string' ? plain(data.message) : ''
}

async function send() {
  if (busy.value) return
  error.value = ''
  response.value = null
  copyStatus.value = ''
  busy.value = true
  controller = new AbortController()
  try {
    const url = requestURL.value
    if (!/^\/api\/method\/university_communications(?:\.[a-z_][a-z0-9_]*)+$/i.test(url.pathname)
        || url.origin !== origin || url.hash) {
      throw new Error('Choose an Admissions API endpoint from the reference.')
    }
    const missingQuery = queryParameters.filter(parameter => parameter.required && !url.searchParams.get(parameter.name))
    if (missingQuery.length) throw new Error(`Enter a value for ${missingQuery.map(parameter => parameter.name).join(', ')}.`)

    const headers = { Accept: 'application/json' }
    const csrf = document.querySelector('meta[name="csrf-token"]')?.content
    if (csrf) headers['X-Frappe-CSRF-Token'] = csrf
    let payload
    if (bodySchema) {
      const value = parseObject(body.value, 'The request body')
      const missing = (bodySchema.required || []).filter(key => !Object.hasOwn(value, key))
      if (missing.length) throw new Error(`Add these required body fields: ${missing.join(', ')}.`)
      payload = JSON.stringify(value)
      headers['Content-Type'] = 'application/json'
    }

    const started = performance.now()
    const result = await fetch(url, {
      method, headers, body: payload, signal: controller.signal, credentials: 'same-origin', redirect: 'error',
    })
    const contentType = result.headers.get('Content-Type') || ''
    const attachment = result.headers.get('Content-Disposition')
    const binary = result.ok && (attachment || (contentType && !/^(text\/)|json|xml/i.test(contentType)))
    let text = ''
    let blob
    let json = false
    let message = ''
    if (binary) {
      blob = await result.blob()
    } else {
      text = await result.text()
      if (contentType.toLowerCase().includes('json') && text) {
        try {
          const data = JSON.parse(text)
          text = JSON.stringify(data, null, 2)
          json = true
          if (!result.ok) message = responseError(data)
        }
        catch { /* Keep the original body if the server sends invalid JSON. */ }
      }
    }
    response.value = {
      status: result.status, statusText: result.statusText, ok: result.ok, text, blob, json, message,
      headers: Array.from(result.headers), duration: Math.round(performance.now() - started),
      filename: attachment?.match(/filename="?([^";]+)/i)?.[1] || 'api-response',
    }
  } catch (problem) {
    if (!controller.signal.aborted) error.value = problem.message
  } finally {
    busy.value = false
  }
}

async function copy(value, label) {
  try {
    await navigator.clipboard.writeText(value)
    copyStatus.value = `${label} copied.`
  } catch { copyStatus.value = 'Clipboard access is unavailable.' }
}

function download() {
  const href = URL.createObjectURL(response.value.blob)
  const link = document.createElement('a')
  link.href = href
  link.download = response.value.filename
  link.click()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}

onMounted(loadLeadChoices)
onUnmounted(() => {
  controller?.abort()
  leadLookup.abort()
})
</script>

<template>
  <Dialog open title="API playground" size="5xl" @update:open="open => !open && emit('close')">
    <div class="grid min-w-0 gap-4">
      <div class="flex flex-wrap items-start gap-2 rounded-6 bg-surface-gray-1 p-3 text-sm">
        <Badge :label="method" :theme="method === 'GET' ? 'blue' : 'amber'" />
        <code class="min-w-0 flex-1 break-all" aria-label="Request URL">{{ displayedURL }}</code>
        <Button size="sm" variant="ghost" icon-left="lucide-copy" @click="copy(origin + displayedURL, 'URL')">Copy URL</Button>
      </div>
      <p class="text-sm text-ink-gray-6">Lead suggestions come from records you can access. Replace other fictional IDs with records on your site. Requests use your signed-in session and can change data.</p>
      <div class="grid max-h-[min(55dvh,36rem)] min-w-0 gap-4 overflow-y-auto overscroll-contain md:grid-cols-2"
        role="region" aria-label="Request and response panels" tabindex="0">
        <form id="api-playground-request" class="grid min-w-0 content-start gap-3 rounded-8 border border-outline-gray-2 p-3 sm:p-4" @submit.prevent="send">
          <h3 class="text-base font-semibold">Request</h3>
          <template v-for="parameter in queryParameters" :key="parameter.name">
            <Select v-if="parameter.schema.enum?.length" v-model="queryValues[parameter.name]" :options="selectOptions(parameter)"
              :label="parameter.name" :description="parameterHint(parameter)" placeholder="Choose a value" />
            <TextInput v-else :model-value="queryValues[parameter.name]" @update:model-value="value => changeQuery(parameter, value)"
              :label="parameter.name" :description="parameterHint(parameter)" :list="parameter === leadParameter ? 'api-playground-leads' : undefined"
              :placeholder="parameter === leadParameter ? 'Enter a CRM Lead ID' : parameter.schema['x-placeholder'] || `Enter ${parameter.name}`" />
          </template>
          <datalist v-if="leadParameter" id="api-playground-leads">
            <option v-for="lead in visibleLeads" :key="lead.name" :value="lead.name">{{ lead.lead_name }}</option>
          </datalist>
          <label v-if="operation['x-accepts-additional-parameters']" class="grid gap-1.5 text-sm">
            Additional query parameters (JSON)
            <Textarea v-model="additionalQuery" :rows="3" :placeholder="exampleExtraQuery" spellcheck="false" class="font-mono" />
          </label>
          <label v-if="bodySchema" class="grid gap-1.5 text-sm">
            JSON request body
            <Textarea v-model="body" :rows="9" :placeholder="exampleBody" spellcheck="false" class="font-mono" />
          </label>
          <details v-if="bodyFields.length" class="text-sm">
            <summary class="cursor-pointer">Body fields</summary>
            <dl class="mt-2 grid gap-2">
              <div v-for="parameter in bodyFields" :key="parameter.name">
                <dt><code>{{ parameter.name }}</code></dt>
                <dd class="text-xs text-ink-gray-6">{{ parameterHint(parameter) }}</dd>
                <dd v-if="parameter.example !== undefined" class="break-all text-xs text-ink-gray-6">{{ parameter.schema['x-placeholder'] }}</dd>
              </div>
            </dl>
          </details>
          <p v-if="!queryParameters.length && !bodySchema && !operation['x-accepts-additional-parameters']" class="text-sm text-ink-gray-6">This endpoint takes no parameters.</p>
          <Alert v-if="error" :title="error" theme="red" role="alert" />
        </form>
        <section aria-label="API response" class="grid min-w-0 content-start gap-3 rounded-8 border border-outline-gray-2 p-3 sm:p-4">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <h3 class="text-base font-semibold">Response</h3>
            <div v-if="response" class="flex items-center gap-2">
              <Badge :label="`${response.status} ${response.statusText}`.trim()" :theme="response.ok ? 'green' : 'red'" />
              <span class="text-xs text-ink-gray-6">{{ response.duration }} ms</span>
            </div>
          </div>
          <p v-if="busy" class="text-sm text-ink-gray-6" role="status">Waiting for response…</p>
          <p v-else-if="!response" class="text-sm text-ink-gray-6">Send a request to see the result here.</p>
          <template v-else>
            <div v-if="response.blob || response.text" class="flex justify-end">
              <Button v-if="response.blob" size="sm" variant="outline" icon-left="lucide-download" @click="download">Download response</Button>
              <Button v-else size="sm" variant="ghost" icon-left="lucide-copy" @click="copy(response.text, 'Response')">Copy response</Button>
            </div>
            <Alert v-if="response.message" :title="response.message" theme="red" role="alert" />
            <ApiResponseCode v-if="responsePreview" :text="responsePreview" :json="response.json" />
            <p v-else-if="!response.blob" class="text-sm text-ink-gray-6">Empty response body.</p>
            <p v-if="response.text.length > previewLimit" class="text-xs text-ink-gray-6">The preview is shortened. Copy response includes the full body.</p>
            <details class="min-w-0 text-sm">
              <summary class="cursor-pointer text-ink-gray-7">Response headers</summary>
              <dl class="mt-2 grid gap-2">
                <div v-for="[key, value] in response.headers" :key="key" class="min-w-0 break-all text-xs">
                  <dt class="font-medium">{{ key }}</dt><dd class="text-ink-gray-6">{{ value }}</dd>
                </div>
              </dl>
            </details>
          </template>
          <p v-if="copyStatus" class="text-xs text-ink-gray-6" role="status">{{ copyStatus }}</p>
        </section>
      </div>
    </div>
    <template #actions>
      <Button v-if="queryParameters.length || bodySchema || operation['x-accepts-additional-parameters']"
        variant="ghost" :disabled="busy" @click="reset(false)">Clear inputs</Button>
      <Button v-if="Object.keys(sample).length" variant="ghost" :disabled="busy" @click="reset()">Use example</Button>
      <Button variant="outline" @click="emit('close')">Close</Button>
      <Button variant="solid" type="submit" form="api-playground-request" icon-left="lucide-send" :loading="busy" :disabled="busy">Send request</Button>
    </template>
  </Dialog>
</template>
