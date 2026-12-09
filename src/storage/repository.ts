import { z } from 'zod'
import { checklistSchema, inspectionSchema, type Checklist, type Inspection } from '../../shared/schemas/domain'
import { jsonBody, request } from '../services/api'

export type StoredReport = {
  inspectionId: string; filename: string; format: 'pdf' | 'docx' | 'xlsx' | 'zip'; revision: string; generatedAt: string;
}
const workspaceResponse = z.object({ records: z.array(inspectionSchema), invalid: z.number() })
const asset = (path: string) => request(path).then(result => result.blob())

export const repository = {
  async list() {
    return workspaceResponse.parse(await (await request('/inspections')).json())
  },
  async save(record: Inspection, files = new Map<string, Blob>(), expected?: string) {
    const form = new FormData()
    form.set('record', JSON.stringify(inspectionSchema.parse(record)))
    if (expected) form.set('expected', expected)
    for (const [id, file] of files) form.append('file:' + id, file, 'source')
    const result = await request('/inspections/' + encodeURIComponent(record.id), { method: 'PUT', body: form })
    return inspectionSchema.parse(await result.json())
  },
  async validate(id: string) {
    const result = await request('/inspections/' + encodeURIComponent(id) + '/validate', { method: 'POST' })
    return inspectionSchema.parse(await result.json())
  },
  async remove(id: string) { await request('/inspections/' + encodeURIComponent(id), { method: 'DELETE' }) },
  blob(id: string) { return asset('/documents/' + encodeURIComponent(id)) },
}
export async function getChecklists() {
  return z.array(checklistSchema).parse(await (await request('/checklists')).json())
}
export async function saveChecklist(value: Checklist) {
  await request('/checklists/' + encodeURIComponent(value.id), jsonBody('PUT', checklistSchema.parse(value)))
}
export async function getSetting(key: string) {
  return z.object({ value: z.string().nullable() }).parse(await (await request('/settings/' + key)).json()).value
}
export async function setSetting(key: string, value: string) { await request('/settings/' + key, jsonBody('PUT', { value })) }
export async function getReports(id: string): Promise<StoredReport[]> {
  const result = await request('/inspections/' + encodeURIComponent(id) + '/reports')
  return z.array(z.object({ inspectionId: z.string(), filename: z.string(), format: z.enum(['pdf', 'docx', 'xlsx', 'zip']),
    revision: z.iso.datetime(), generatedAt: z.iso.datetime() })).parse(await result.json())
}
export function savedReport(report: StoredReport) {
  return asset('/inspections/' + encodeURIComponent(report.inspectionId) + '/reports/' + report.format)
}
export async function exportWorkspace() { return (await request('/workspace/backup')).json() }
export async function restoreWorkspace(input: unknown) { await request('/workspace/backup', jsonBody('PUT', input)) }
export async function clearWorkspace() { await request('/workspace', { method: 'DELETE' }) }

