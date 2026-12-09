import { labels, type Inspection } from '../../shared/schemas/domain'

export type Filters = { from: string; to: string; category: string; status: string; severity: string; supplier: string; kind: string }
export const emptyFilters: Filters = { from: '', to: '', category: '', status: '', severity: '', supplier: '', kind: '' }
export function filterRecords(records: Inspection[], filters: Filters) {
  return records.filter(record =>
    (!filters.from || record.date >= filters.from) && (!filters.to || record.date <= filters.to) &&
    (!filters.category || filters.category === record.category) && (!filters.status || filters.status === record.status) &&
    (!filters.severity || record.findings.some(finding => finding.severity === filters.severity)) &&
    (!filters.supplier || record.supplier.toLowerCase().includes(filters.supplier.toLowerCase())) &&
    (!filters.kind || record.documents.some(doc => doc.kind === filters.kind)))
}
function counts(values: string[]) {
  const results = new Map<string, number>()
  for (const value of values) results.set(value, (results.get(value) ?? 0) + 1)
  return Array.from(results, ([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value)
}
export const average = (items: number[]) => items.length ? items.reduce((sum, value) => sum + value, 0) / items.length : null
export const approved = (record: Inspection) => record.status === 'Approved' || (record.status === 'Archived' && record.audit.some(row => row.action === 'Status changed' && row.after === 'Approved'))
export function metrics(records: Inspection[], filters: Filters = emptyFilters) {
  const passed = records.filter(approved)
  const findings = records.flatMap(row => row.findings).filter(row => !filters.severity || row.severity === filters.severity)
  const docs = records.flatMap(row => row.documents).filter(row => !filters.kind || row.kind === filters.kind)
  const results = docs.flatMap(doc => doc.extractions)
  const issues = findings.filter(row => !['Pass', 'Not Applicable'].includes(row.override?.outcome ?? row.outcome))
  const successful = results.filter(row => !row.error)
  const reviewed = records.filter(row => row.audit.some(event => ['Field corrected', 'Field reviewed', 'Finding reviewed', 'Finding overridden'].includes(event.action)) || approved(row))
  const times = new Map<string, number>()
  records.forEach(row => times.set(row.date, (times.get(row.date) ?? 0) + 1))
  const processing = new Map<string, number[]>()
  for (const record of records) {
    const durations = record.documents.filter(doc => !filters.kind || doc.kind === filters.kind)
      .flatMap(doc => doc.extractions.filter(run => run.method !== 'fixture' && !run.error).map(run => run.durationMs / 1000))
    if (durations.length) processing.set(record.date, [...(processing.get(record.date) ?? []), ...durations])
  }
  const manualSamples = records.flatMap(row => row.manualMinutes === null ? [] : [row.manualMinutes])
  return {
    total: records.length, waiting: records.filter(record => record.status === 'Awaiting Review').length,
    completed: passed.length, failed: issues.filter(row => (row.override?.outcome ?? row.outcome) === 'Fail').length,
    docs: docs.filter(row => row.extractions.some(result => !result.error)).length,
    errors: results.length - successful.length,
    averageSeconds: average(successful.filter(row => row.method !== 'fixture').map(row => row.durationMs / 1000)),
    totalSeconds: successful.filter(row => row.method !== 'fixture').reduce((sum, row) => sum + row.durationMs / 1000, 0),
    ocrSeconds: average(successful.filter(row => row.method === 'ocr').map(row => row.durationMs / 1000)),
    aiSeconds: average(successful.filter(row => row.method === 'gemini').map(row => row.durationMs / 1000)),
    manualMinutes: average(manualSamples),
    preparationMinutes: average(records.flatMap(row => {
      const review = row.audit.find(entry => entry.action === 'Status changed' && entry.after === 'Awaiting Review')
      return review ? [(Date.parse(review.at) - Date.parse(row.createdAt)) / 60000] : []
    })),
    reviews: reviewed.length,
    completionRate: records.length ? passed.length / records.length : 0,
    issueDistribution: counts(issues.map(row => row.override?.outcome ?? row.outcome)),
    missing: counts(issues.filter(row => (row.override?.outcome ?? row.outcome) === 'Missing').map(row => labels[row.field] ?? row.field)),
    discrepancies: counts(issues.filter(row => row.rule === 'Cross-document comparison').map(row => labels[row.field] ?? row.field)),
    statuses: counts(records.map(row => row.status)),
    volume: Array.from(times, ([name, value]) => ({ name, value })).sort((a, b) => a.name.localeCompare(b.name)),
    processing: Array.from(processing, ([name, values]) => ({ name, value: Math.round((average(values) ?? 0) * 10) / 10 }))
      .sort((a, b) => a.name.localeCompare(b.name)),
    reviewDistribution: counts(records.map(row => reviewed.includes(row) ? 'Reviewed' : 'Review pending')),
  }
}
export function metricRows(records: Inspection[], filters = emptyFilters) {
  const m = metrics(records, filters)
  return [
    ['Inspections', m.total], ['Awaiting review', m.waiting], ['Completed inspections', m.completed], ['Completion rate (%)', m.completionRate * 100],
    ['Failed checklist items', m.failed], ['Documents processed', m.docs], ['Extraction errors', m.errors],
    ['Average extraction (s)', m.averageSeconds], ['Total extraction (s)', m.totalSeconds], ['Average OCR (s)', m.ocrSeconds],
    ['Average Gemini (s)', m.aiSeconds], ['Average preparation (min)', m.preparationMinutes],
    ['Recorded manual baseline (min)', m.manualMinutes], ['Human reviewed inspections', m.reviews],
    ['Human review frequency (%)', m.total ? m.reviews / m.total * 100 : null],
    ...m.discrepancies.map(row => ['Discrepancy · ' + row.name, row.value]),
  ] satisfies (string | number | null)[][]
}

