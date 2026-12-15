import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { existsSync } from 'node:fs'
import { setTimeout } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const envFile = fileURLToPath(new URL('../../.env', import.meta.url))
if (existsSync(envFile)) process.loadEnvFile(envFile)
const origin = new URL(process.env.UC_E2E_URL || `http://localhost:${process.env.UC_HTTP_PORT || 8000}`)
assert(origin.protocol === 'http:' && ['localhost', '127.0.0.1', 'admissions.localhost'].includes(origin.hostname),
  'Run the founder test against the local Compose demo.')
assert(process.env.UC_DEMO_PASSWORD, 'Set UC_DEMO_PASSWORD or run the local Compose setup first.')

const browser = await chromium.launch(process.env.UC_E2E_BROWSER_CHANNEL ? { channel: process.env.UC_E2E_BROWSER_CHANNEL } : {})
const runId = randomUUID().slice(0, 8)
const applicant = `Founder QA ${runId}`
const managerUser = 'manager@example.test'
const counsellorUser = 'counsellor@example.test'
const reviewerUser = 'manager.two@example.test'
const browserErrors = []
let phase = 'login'
let restoreLayout

function route(path) {
  return new URL('/admissions#/' + path, origin)
}

function method(path) {
  return new URL('/api/method/university_communications.' + path, origin)
}

async function signIn(user, initial) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } })
  const login = await context.request.post(new URL('/api/method/login', origin).href, {
    form: { usr: user, pwd: process.env.UC_DEMO_PASSWORD },
  })
  assert(login.ok(), `Demo login for ${user} returned HTTP ${login.status()}.`)
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  page.on('pageerror', error => browserErrors.push(error.message))
  await page.goto(route(initial).href)
  const csrf = await page.locator('meta[name="csrf-token"]').getAttribute('content')
  return { context, page, csrf }
}

async function request(session, path, args = {}, post = false) {
  const url = method(path)
  if (!post) url.search = new URLSearchParams(args)
  return post
    ? session.context.request.post(url.href, { headers: { 'X-Frappe-CSRF-Token': session.csrf }, data: args })
    : session.context.request.get(url.href)
}

async function api(session, path, args, post) {
  const response = await request(session, path, args, post)
  const payload = await response.json()
  assert(response.ok(), `${path} returned HTTP ${response.status()} (${payload.exc_type || 'request error'}).`)
  return payload.message
}

async function until(description, check) {
  const deadline = Date.now() + 25000
  while (Date.now() < deadline) {
    const result = await check()
    if (result) return result
    await setTimeout(350)
  }
  assert.fail(`Timed out waiting for ${description}.`)
}

const heading = (page, name) => page.getByRole('heading', { name, exact: true }).waitFor()
const button = (scope, name) => scope.getByRole('button', { name, exact: true })

async function choose(scope, page, label, value) {
  const select = label ? scope.getByRole('combobox', { name: label }) : scope.getByRole('combobox').first()
  await select.click()
  await page.getByRole('option', { name: value, exact: true }).click()
}

try {
  const manager = await signIn(managerUser, 'analytics')
  await heading(manager.page, 'Manager dashboard')
  await heading(manager.page, 'Admissions conversion funnel')
  assert.equal((await api(manager, 'api.bootstrap')).mode, 'Dummy')
  const counsellor = await signIn(counsellorUser, 'today')
  await heading(counsellor.page, 'Today')
  const previousLayout = await api(counsellor, 'workspace.load_layout')
  if (previousLayout) restoreLayout = () => api(counsellor, 'workspace.save_layout', { layout: previousLayout }, true)
  const other = await signIn('counsellor.two@example.test', 'providers')
  await heading(other.page, 'Admissions leads')
  const reviewer = await signIn(reviewerUser, 'campaigns')
  await heading(reviewer.page, 'Campaigns')
  const guest = await browser.newContext()
  assert([401, 403].includes((await guest.request.get(method('diagnostics.health').href)).status()))

  phase = 'intake and assignment'
  const phone = '+91000' + (parseInt(runId.slice(0, 6), 16) % 10000000).toString().padStart(7, '0')
  const { name: lead } = await api(manager, 'api.create_lead', {
    first_name: 'Founder QA', last_name: runId, programme: 'B.Tech Computer Science', phone,
    email: `founder-qa-${runId}@example.test`, source: applicant, source_key: `founder-qa-${runId}`,
  }, true)
  const assignment = await api(manager, 'api.lead_detail', { name: lead })
  for (const endpoint of assignment.endpoints) {
    await api(manager, 'consent.verify_recipient', { lead, endpoint: endpoint.name, evidence: 'Fictional QA identity' }, true)
    await api(manager, 'api.record_consent', { lead, channel: endpoint.channel, action: 'Grant', evidence: 'Fictional QA consent' }, true)
  }
  await button(manager.page, 'Profile menu').click()
  await manager.page.getByRole('menuitem', { name: 'My Frappe profile' }).waitFor()
  await manager.page.keyboard.press('Escape')
  await manager.page.keyboard.press('Control+k')
  const search = manager.page.getByRole('dialog', { name: 'Search workspace' })
  await search.getByLabel('Search workspace').fill(applicant)
  await search.getByRole('group', { name: 'Leads', exact: true }).getByRole('option', { name: new RegExp(applicant) }).waitFor()
  await search.getByLabel('Search workspace').press('Enter')
  await heading(manager.page, applicant)
  await button(manager.page, 'Reassign').click()
  const reassign = manager.page.getByRole('dialog')
  const counsellorName = (await api(counsellor, 'api.bootstrap')).full_name
  await choose(reassign, manager.page, 'Counsellor', counsellorName)
  await button(reassign, 'Reassign').click()
  await until('persisted lead ownership', async () => (await api(manager, 'api.lead_detail', { name: lead })).lead.lead_owner === counsellorUser)
  await until('assignment notification', async () => (await api(counsellor, 'notifications.inbox')).items
    .some(row => row.document_name === lead && row.title.includes('Lead assigned')))
  await counsellor.page.getByRole('button', { name: /^Notifications/ }).click()
  await counsellor.page.getByRole('dialog', { name: 'Notifications' }).getByText('Lead assigned', { exact: true }).first().waitFor()
  await counsellor.page.keyboard.press('Escape')
  assert.equal((await request(other, 'api.lead_detail', { name: lead })).status(), 403)
  const nativeLead = new URL('/api/resource/CRM%20Lead/' + encodeURIComponent(lead), origin)
  assert((await counsellor.context.request.get(nativeLead.href)).ok())
  assert.equal((await other.context.request.get(nativeLead.href)).status(), 403)
  console.log('Passed role navigation, native lead permissions and persisted assignment')

  phase = 'workspace and WhatsApp'
  const page = counsellor.page
  const leadRoute = route('lead/' + lead)
  await page.goto(leadRoute.href)
  await heading(page, applicant)
  const dock = page.locator('.lead-dock')
  const layoutSaved = page.waitForResponse(res => res.url().includes('workspace.save_layout') && res.ok())
  await button(page, 'Layout').click()
  await button(page, 'Side by side').click()
  await layoutSaved
  await page.reload()
  await until('restored split groups', async () => (await dock.locator('.dv-groupview').count()) > 1)
  const sash = dock.locator('.dv-sash').first()
  const grip = await sash.boundingBox()
  assert(grip, 'The split workspace should expose a resize handle.')
  const beforeSize = await dock.locator('.dv-groupview').first().boundingBox()
  const resized = page.waitForResponse(res => res.url().includes('workspace.save_layout') && res.ok())
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2)
  await page.mouse.down()
  await page.mouse.move(grip.x + grip.width / 2 + (grip.width < grip.height ? 42 : 0),
    grip.y + grip.height / 2 + (grip.height <= grip.width ? 42 : 0), { steps: 5 })
  await page.mouse.up()
  await resized
  const afterSize = await dock.locator('.dv-groupview').first().boundingBox()
  assert(beforeSize.width !== afterSize.width || beforeSize.height !== afterSize.height, 'Dock resize changed the group dimensions.')
  await dock.locator('.dv-tab').filter({ hasText: /^WhatsApp$/ }).click()
  const chat = page.getByRole('region', { name: 'WhatsApp conversation' })
  assert(await chat.getByLabel('WhatsApp reply').isDisabled())
  await button(chat, 'Choose template').click()
  await choose(page.getByRole('dialog'), page, 'WhatsApp template', 'Campus visit invitation')
  await button(page, 'Use template').click()
  await button(chat, 'Queue WhatsApp').click()
  await until('WhatsApp delivered', async () => (await api(counsellor, 'api.lead_detail', { name: lead })).outbox
    .find(row => row.channel === 'WhatsApp' && row.state === 'Delivered'))

  await manager.page.goto(route('providers').href)
  await heading(manager.page, 'Integration diagnostics')
  await manager.page.getByRole('tab', { name: 'Demo scenarios' }).click()
  await manager.page.getByLabel('Enquiry ID').fill(lead)
  const reply = 'Could you share the programme brochure?'
  await manager.page.getByLabel('Applicant message').fill(reply)
  await button(manager.page, 'Run scenario').click()
  await manager.page.getByText('Applicant reply received.', { exact: true }).waitFor()
  await page.reload()
  await dock.locator('.dv-tab').filter({ hasText: /^WhatsApp$/ }).click()
  await chat.getByText(reply, { exact: true }).waitFor()
  const reference = page.locator('#lead-reference')
  await reference.getByRole('button', { name: /Computer Science sample brochure/ }).click()
  await button(reference, 'Prepare WhatsApp').click()
  await button(reference, 'Simulate WhatsApp share').click()
  await until('brochure delivered', async () => (await api(counsellor, 'api.lead_detail', { name: lead })).outbox
    .find(row => row.state === 'Delivered' && row.content.startsWith('Computer Science sample brochure')))
  console.log('Passed split layout persistence, WhatsApp template, applicant reply and brochure delivery')

  phase = 'call, wrap-up and SMS'
  await dock.locator('.dv-tab').filter({ hasText: /^Calling$/ }).click()
  await button(page.getByRole('region', { name: 'Calling console and history' }), 'Call').click()
  const callDialog = page.getByRole('dialog')
  await button(callDialog, 'Start call').click()
  await button(callDialog, 'End call').waitFor()
  await callDialog.getByRole('button', { name: /About B.Tech Computer Science/ }).click()
  await button(callDialog, 'Minimize').click()
  await page.goto(route('calls').href)
  await page.getByRole('button', { name: /Connected.*Founder QA/ }).click()
  await button(page.getByRole('complementary', { name: 'Call Center' }), 'Call details').click()
  await button(callDialog, 'End call').click()
  await button(callDialog, 'Save call summary').waitFor()
  await callDialog.getByPlaceholder('Questions, advice and agreed next steps').fill('Fictional applicant requested a campus tour.')
  await choose(callDialog, page, 'Outcome', 'Interested')
  await choose(callDialog, page, 'Update admission stage', 'Interested')
  await button(callDialog, 'Save call summary').click()
  await until('persisted stage and wrap-up', async () => {
    const detail = await api(counsellor, 'api.lead_detail', { name: lead })
    return detail.lead.uc_stage === 'Interested' && detail.notes.some(row => row.content.includes('Fictional applicant'))
  })
  const callHistory = await api(counsellor, 'calls.history', { lead })
  const callLog = callHistory.items.find(item => item.state === 'Completed').call_log
  assert((await request(counsellor, 'calls.recording', { name: callLog })).ok())
  assert.equal((await request(other, 'calls.recording', { name: callLog })).status(), 403)
  const nextDay = new Date(Date.now() + 86400000).toISOString().slice(0, 10) + ' 14:00:00'
  const task = await api(counsellor, 'productivity.create_task', {
    lead, due: nextDay, kind: 'Callback', priority: 'Medium', notes: 'Return the fictional campus tour enquiry',
  }, true)
  assert((await api(counsellor, 'api.lead_detail', { name: lead })).tasks.some(row => row.name === task.name))
  await page.goto(leadRoute.href)
  await dock.locator('.dv-tab').filter({ hasText: /^SMS$/ }).click()
  const sms = page.getByRole('region', { name: 'SMS messaging' })
  await choose(sms, page, 'Approved SMS template', 'Counselling follow-up')
  await button(sms, 'Queue SMS').click()
  await until('SMS delivered', async () => (await api(counsellor, 'api.lead_detail', { name: lead })).outbox
    .find(row => row.channel === 'SMS' && row.state === 'Delivered'))
  await page.goto(route('conversations').href)
  await page.getByLabel('Find a conversation').fill(applicant)
  await page.getByRole('region', { name: 'Inbox' }).getByRole('button', { name: new RegExp(applicant) }).first().click()
  await button(page, 'Open enquiry').waitFor()
  assert((await api(other, 'search.results', { query: applicant })).items.every(item => item.id !== lead))
  assert((await api(other, 'whatsapp.inbox', { query: applicant })).items.every(item => item.lead !== lead))
  await manager.page.goto(route('developer').href)
  await heading(manager.page, 'Developer reference')
  await manager.page.getByText('calls.call_center', { exact: true }).waitFor()
  assert.equal((await request(other, 'developer.contract')).status(), 403)
  console.log('Passed active call navigation, reference, wrap-up, callback task and SMS delivery')

  phase = 'API playground'
  await manager.page.getByRole('searchbox', { name: 'Filter API operations' }).fill('api.list_leads')
  const playground = manager.page.getByRole('dialog', { name: 'API playground' })
  for (const httpMethod of ['GET', 'POST']) {
    const operation = manager.page.locator('summary').filter({
      has: manager.page.getByText('api.list_leads', { exact: true }),
    }).filter({ has: manager.page.getByText(httpMethod, { exact: true }) })
    await operation.click()
    await button(operation.locator('..'), 'Try this endpoint').click()
    if (httpMethod === 'GET') {
      const search = playground.getByLabel('search', { exact: true })
      assert.equal(await search.inputValue(), 'Asha')
      assert.equal(await search.getAttribute('placeholder'), 'For example, Asha')
      await button(playground, 'Clear inputs').click()
      assert.equal(await search.inputValue(), '')
      await button(playground, 'Use example').click()
      assert.equal(await search.inputValue(), 'Asha')
      await search.fill(applicant)
    } else {
      const body = playground.getByLabel('JSON request body')
      assert.equal(JSON.parse(await body.inputValue()).search, 'Asha')
      await body.fill('{')
      await button(playground, 'Send request').click()
      await playground.getByText('The request body must contain valid JSON.', { exact: true }).waitFor()
      await body.fill(JSON.stringify({ search: applicant }))
    }
    await button(playground, 'Send request').click()
    await playground.getByRole('region', { name: 'API response' }).getByText(/^200\b/).waitFor()
    assert(JSON.parse(await playground.getByLabel('Response body').textContent()).message.items.some(row => row.name === lead))
    await button(playground, 'Close').last().click()
    await playground.waitFor({ state: 'hidden' })
  }
  await manager.page.getByRole('searchbox', { name: 'Filter API operations' }).fill('activity.timeline')
  const timelineOperation = manager.page.locator('summary').filter({
    has: manager.page.getByText('activity.timeline', { exact: true }),
  }).filter({ has: manager.page.getByText('GET', { exact: true }) })
  await timelineOperation.click()
  await button(timelineOperation.locator('..'), 'Try this endpoint').click()
  const exampleLead = playground.getByLabel('lead', { exact: true })
  await until('a real lead in the timeline request example', async () => !!await exampleLead.inputValue())
  assert.notEqual(await exampleLead.inputValue(), 'CRM-LEAD-DEMO-0001')
  await choose(playground, manager.page, 'kind', 'WhatsApp')
  await button(playground, 'Send request').click()
  const timelineResponse = playground.getByRole('region', { name: 'API response' })
  await timelineResponse.getByText(/^200\b/).waitFor()
  const coloredBody = timelineResponse.getByLabel('Response body')
  assert(Array.isArray(JSON.parse(await coloredBody.textContent()).message.items))
  assert(await coloredBody.locator('.json-key').count() > 0)
  await exampleLead.fill('CRM-LEAD-DEMO-DOES-NOT-EXIST')
  await button(playground, 'Send request').click()
  await timelineResponse.getByText(/^404\b/).waitFor()
  await timelineResponse.getByRole('alert').getByText(/CRM-LEAD-DEMO-DOES-NOT-EXIST/).waitFor()
  await button(playground, 'Close').last().click()
  await playground.waitFor({ state: 'hidden' })
  console.log('Passed API playground examples, request validation, colored JSON, and readable errors')

  phase = 'consent, campaign and responsive layout'
  await api(manager, 'api.record_consent', { lead, channel: 'WhatsApp', action: 'Revoke', evidence: 'Fictional QA opt-out' }, true)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(leadRoute.href)
  const mobile = page.getByRole('radiogroup', { name: 'Communication channels' })
  await mobile.getByRole('radio', { name: 'WhatsApp', exact: true }).click()
  await chat.getByText(/opted out/i).first().waitFor()
  assert(await button(chat, 'Queue WhatsApp').isDisabled())
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390)
  const activities = (await api(counsellor, 'activity.timeline', { lead })).items
  for (const kind of ['WhatsApp', 'SMS', 'Call', 'Task', 'Consent', 'Stage']) assert(activities.some(row => row.kind === kind), kind)
  const seededLead = (await api(counsellor, 'api.list_leads', { search: 'Vihaan Desai' })).items[0]
  await page.goto(route('lead/' + seededLead.name + '?panel=whatsapp').href)
  await heading(page, 'Vihaan Desai')
  await chat.getByText(/opted out/i).first().waitFor()

  await manager.page.goto(route('campaigns').href)
  await button(manager.page, 'New campaign').click()
  await manager.page.getByLabel('Campaign name').fill(`Founder QA campaign ${runId}`)
  await manager.page.getByLabel('Purpose').fill('Fictional QA campaign')
  await choose(manager.page, manager.page, 'Channel', 'SMS')
  await choose(manager.page, manager.page, 'Approved template', 'Counselling follow-up')
  await choose(manager.page, manager.page, 'Enquiry source', applicant)
  await button(manager.page, 'Save draft').click()
  await heading(manager.page, `Founder QA campaign ${runId}`)
  const campaign = manager.page.url().split('#/campaign/')[1]
  assert(campaign)
  await button(manager.page, 'Preview audience').click()
  await button(manager.page, 'Request approval').click()
  await until('requested review', async () => (await api(manager, 'campaigns.get_campaign', { name: campaign })).campaign.review_requested_at)
  assert.equal(await button(manager.page, 'Approve campaign').count(), 0)
  await reviewer.page.goto(route('campaign/' + campaign).href)
  await button(reviewer.page, 'Approve campaign').click()
  await button(reviewer.page, 'Queue simulation').click()
  const report = await until('campaign delivery report', async () => {
    const result = await api(reviewer, 'campaigns.get_campaign', { name: campaign })
    return result.delivery.counts.Delivered === 1 && result
  })
  assert.equal(report.campaign.approved_by, reviewerUser)
  await reviewer.page.goto(route('analytics').href)
  await heading(reviewer.page, 'Admissions conversion funnel')
  assert.deepEqual(browserErrors, [])
  console.log('Passed mobile consent block, activity timeline and independent campaign approval and delivery')
} catch (error) {
  console.error(`Founder check failed during ${phase}.`)
  throw error
} finally {
  try {
    if (restoreLayout) await restoreLayout()
  } finally {
    await browser.close()
  }
}
