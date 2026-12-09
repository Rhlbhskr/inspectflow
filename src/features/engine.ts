import type { Checklist, Field, Inspection, Status } from '../../shared/schemas/domain'

const transitions: Record<Status, Status[]> = {
  Draft: ['Documents Uploaded', 'Archived'],
  'Documents Uploaded': ['Processing', 'Awaiting Review', 'Archived'],
  Processing: ['Awaiting Review', 'Documents Uploaded', 'Corrections Required'],
  'Awaiting Review': ['Processing', 'Corrections Required', 'Approved', 'Archived'],
  'Corrections Required': ['Processing', 'Awaiting Review', 'Archived'],
  Approved: ['Archived'],
  Archived: [],
}

export function audit(record: Inspection, action: string, reason = '', before?: unknown, after?: unknown): Inspection {
  const at = new Date(Math.max(Date.now(), Date.parse(record.updatedAt) + 1)).toISOString()
  return { ...record, updatedAt: at, audit: [...record.audit, { at, actor: record.reviewer || 'Local reviewer', action, reason, before, after }] }
}

export function transition(record: Inspection, status: Status, reason = ''): Inspection {
  if (!transitions[record.status].includes(status)) throw new Error('This status change is unavailable.')
  if (status === 'Approved' && !canApprove(record)) throw new Error('Resolve or review all findings before approval.')
  if (status === 'Corrections Required' && !reason.trim()) throw new Error('Enter the changes needed before requesting corrections.')
  return audit({ ...record, status }, 'Status changed', reason, record.status, status)
}

export function canApprove(record: Inspection) {
  return record.status === 'Awaiting Review' && record.findings.length > 0 && record.documents.some(doc =>
    doc.extractions.some(result => !result.error && result.fields.some(field => field.state === 'extracted' && field.value && field.review !== 'Rejected'))) &&
    record.findings.every(finding => finding.decision === 'Accepted' || !!finding.override)
}

export const fieldId = (field: Pick<Field, 'documentId' | 'key' | 'line'>) => [field.documentId, field.line ?? 0, field.key].join(':')

// Review displays the evidence and corrections already persisted by the backend.
export function effectiveFields(record: Inspection) {
  const latest = new Map<string, Field>()
  for (const doc of record.documents) for (const run of doc.extractions) for (const field of run.fields) {
    const key = fieldId(field)
    if (field.state !== 'missing' || latest.get(key)?.state === 'missing' || !latest.has(key)) latest.set(key, field)
  }
  for (const [key, field] of Object.entries(record.corrections)) latest.set(key, field)
  return Array.from(latest.values())
}

export function newInspection(input: Pick<Inspection, 'client' | 'supplier' | 'category' | 'reviewer' | 'date'>, checklist: Checklist): Inspection {
  const now = new Date()
  const id = crypto.randomUUID()
  return audit({ version: 1, ...input, id, reference: 'IF-' + now.getFullYear() + '-' + id.slice(0, 10).toUpperCase(),
    status: 'Draft', checklistId: checklist.id, rules: checklist.rules, synthetic: false, createdAt: now.toISOString(), updatedAt: now.toISOString(),
    documents: [], corrections: {}, findings: [], audit: [], comments: [], manualMinutes: null }, 'Inspection created')
}

