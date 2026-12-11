import { reactive } from 'vue'

export const workspaceContext = Symbol('lead workspace')
export const panelTitles = Object.freeze({
  applicant: 'Applicant', whatsapp: 'WhatsApp', calling: 'Calling', sms: 'SMS',
  activity: 'Activity', notes: 'Notes', tasks: 'Follow-ups', reference: 'Reference library',
})
export const drafts = reactive(new Map())
export const callDrafts = reactive(new Map())
export const layouts = new Map()

export function leadDraft(lead, channel) {
  const key = `${lead}:${channel}`
  if (!drafts.has(key)) drafts.set(key, { template: '', reply: '', replyTo: null, attachment: null })
  return drafts.get(key)
}
