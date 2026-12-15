import { reactive } from 'vue'

export const workspaceContext = Symbol('lead workspace')
export const panelTitles = Object.freeze({
  whatsapp: 'WhatsApp', calling: 'Calling', sms: 'SMS', reference: 'Reference library',
})
export const drafts = reactive(new Map())
export const callDrafts = reactive(new Map())
export const layouts = new Map()

export function leadDraft(lead, channel, endpoint, user) {
  const key = JSON.stringify([user, lead, channel, endpoint || null])
  if (!drafts.has(key)) drafts.set(key, { template: '', reply: '', replyTo: null, attachment: null })
  return drafts.get(key)
}
