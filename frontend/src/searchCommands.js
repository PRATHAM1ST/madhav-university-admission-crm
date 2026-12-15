const leadViews = [
  ['all', 'All leads'], ['mine', 'My leads'], ['intake', 'Unassigned leads'],
  ['new', 'New enquiries'], ['hot', 'Hot leads'], ['today', 'Follow-ups due today'],
  ['overdue', 'Overdue follow-ups'], ['uncontacted', 'Uncontacted leads'], ['recent', 'Recently contacted'],
  ['application', 'Application pending'], ['documents', 'Documents pending'], ['admitted', 'Admission confirmed'],
  ['lost', 'Lost leads'], ['assigned', 'Assigned leads'],
]

function command(key, title, icon, options = {}) {
  return { key, title, icon, group: 'On this page', ...options }
}

export function workspaceCommands({ navigation, page, lead, boot, routeQuery }) {
  if (!boot) return []
  const open = (key, title, icon, to, group = 'Navigate', keywords) => command(key, title, icon, { to, group, keywords })
  const action = (key, title, icon, value = key) => command(key, title, icon, { action: value })
  const commands = [
    command('create-lead', 'Create Lead', 'lucide-plus', { action: 'new-lead', group: 'Create', keywords: 'new enquiry applicant' }),
    open('personal-note', 'Create personal note', 'lucide-plus', { name: 'reference', query: { create: 'note' } }, 'Create'),
    ...navigation.map(([id, label, icon]) => open(`navigate-${id}`, label, icon, { name: id }, 'Navigate',
      { analytics: 'dashboard reporting', conversations: 'messages whatsapp sms inbox', calls: 'call logs phone' }[id])),
    open('crm-dashboard', 'CRM Dashboard', 'lucide-layout-dashboard', '/crm/dashboard'),
    open('crm', 'Open Frappe CRM', 'lucide-external-link', '/crm'),
    open('profile', 'My Frappe profile', 'lucide-user-round', '/app/user/' + encodeURIComponent(boot.user), 'Settings'),
  ]
  if (boot.is_manager) {
    commands.push(open('create-campaign', 'Create campaign', 'lucide-plus', { name: 'campaigns', query: { create: '1' } }, 'Create'))
    commands.push(open('settings-providers', 'Provider settings and demo scenarios', 'lucide-settings-2', { name: 'providers' }, 'Settings'))
  }
  if (page === 'leads') {
    commands.push(command('refresh', 'Refresh lead list', 'lucide-refresh-cw', { action: 'refresh' }))
    const change = (key, value, title = value) => open(`filter-${key}-${value}`, title, 'lucide-filter',
      { name: 'leads', query: { ...routeQuery, [key]: value || undefined } })
    commands.push(command('switch-view', 'Switch lead view', 'lucide-layout-list', {
      items: leadViews.filter(([id]) => boot.is_manager || id !== 'intake').map(([value, title]) => change('view', value, title)),
    }))
    commands.push(command('filter-list', 'Filter lead list', 'lucide-filter', {
      items: [
        ...boot.stages.map(value => change('stage', value)),
        ...boot.programmes.map(value => change('programme', value)),
        change('priority', 'High', 'High priority'), change('priority', 'Normal', 'Normal priority'),
      ],
      makeItem: value => change('search', value, `Filter leads by “${value}”`),
    }))
    commands.push(open('clear-filters', 'Clear lead filters', 'lucide-filter-x', { name: 'leads' }, 'On this page'))
  }
  if (page === 'lead' && lead) {
    const tabs = [
      ['applicant', 'Applicant profile', 'lucide-user-round'], ['whatsapp', 'WhatsApp', 'lucide-message-circle'],
      ['sms', 'SMS', 'lucide-message-square'], ['calling', 'Calling', 'lucide-phone'],
      ['activity', 'Activity', 'lucide-activity'], ['reference', 'Reference library', 'lucide-book-open'],
      ['notes', 'Notes', 'lucide-sticky-note'], ['tasks', 'Follow-ups', 'lucide-calendar-check'],
    ]
    commands.push(
      command('lead-stage', 'Change admission stage', 'lucide-signpost', {
        items: boot.stages.map(value => ({ ...action(`stage-${value}`, value, 'lucide-signpost', 'stage'), value })),
      }),
      command('lead-tabs', 'Go to lead section', 'lucide-panel-top', {
        items: tabs.map(([id, name, icon]) => open(id, name, icon,
          { name: 'lead', params: { id: lead.name }, query: { panel: id, jump: id === routeQuery.panel ? String(Date.now()) : undefined } })),
      }),
      action('note', 'Add counselling note', 'lucide-sticky-note'),
      action('schedule', 'Schedule follow-up', 'lucide-calendar-plus'),
      action('call', 'Call applicant', 'lucide-phone'),
      action('profile-edit', 'Edit applicant details', 'lucide-user-round', 'profile'),
      action('copy-id', 'Copy lead ID', 'lucide-copy'),
      action('copy-link', 'Copy lead link', 'lucide-link'),
      ...(lead.email ? [action('copy-email', 'Copy applicant email', 'lucide-mail')] : []),
      ...(lead.mobile_no ? [action('copy-phone', 'Copy applicant phone', 'lucide-copy')] : []),
      open('native-lead', 'Open lead in Frappe CRM', 'lucide-external-link', `/crm/leads/${encodeURIComponent(lead.name)}`, 'On this page'),
    )
    if (boot.is_manager) commands.push(action('reassign', 'Assign counsellor', 'lucide-users'))
  }
  return commands
}
