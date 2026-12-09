import { z } from 'zod'
import { detectMime, LOCAL_MAX, safeName } from '../../shared/files'
import { extractionSchema, type DocumentKind, type DocumentRecord } from '../../shared/schemas/domain'
import { jsonBody, request } from './api'

export type ProcessingOptions = { language: 'eng' | 'ara' | 'eng+ara'; mode: 'local' | 'gemini' | 'compare'; consent: boolean }

export async function makeDocument(blob: File, kind: DocumentKind): Promise<DocumentRecord> {
  if (!blob.size || blob.size > LOCAL_MAX) throw new Error('Choose a file between 1 byte and 20 MiB.')
  const mime = detectMime(new Uint8Array(await blob.slice(0, 8).arrayBuffer()))
  if (!mime) throw new Error('Only valid PDF, JPEG and PNG signatures are supported.')
  return { id: crypto.randomUUID(), name: safeName(blob.name), mime, kind, size: blob.size, addedAt: new Date().toISOString(),
    rotation: 0, grayscale: false, contrast: false, extractions: [] }
}

export async function extractDocument(inspectionId: string, doc: DocumentRecord, options: ProcessingOptions) {
  const body = jsonBody('POST', { documentId: doc.id, method: options.mode, language: options.language, consent: options.consent })
  const response = await request('/inspections/' + encodeURIComponent(inspectionId) + '/extract', {
    ...body, headers: { ...body.headers, 'Idempotency-Key': crypto.randomUUID() }, signal: AbortSignal.timeout(260_000),
  })
  return z.object({ runs: z.array(extractionSchema) }).parse(await response.json()).runs
}

