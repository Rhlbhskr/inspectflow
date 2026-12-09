import { expect, it } from 'vitest'
import { extractionSchema, inspectionSchema, type Checklist, type Extraction } from '../../shared/schemas/domain'
import { detectMime, safeName } from '../../shared/files'
import { audit, effectiveFields, fieldId, newInspection, transition } from '../../src/features/engine'
import { safeCell } from '../../src/services/download'
import { createRule } from '../../src/features/checklists'

const category = 'General consumer goods'
const checklist: Checklist = { id: 'local', name: 'Local', rules: [createRule(category)] }
const input = { client: 'Client', supplier: 'Supplier', reviewer: 'Casey', date: '2026-12-08', category } as const
const extraction: Extraction = { version: 1, documentId: 'invoice', method: 'pdf-text', durationMs: 12, pages: [],
  fields: [{ documentId: 'invoice', method: 'pdf-text', review: 'Pending', key: 'invoiceNumber',
    value: 'INV-101', state: 'extracted', page: 1, line: null, evidence: 'Invoice number: INV-101' }] }

it('starts a versioned draft and captures transitions with reasons', () => {
  const draft = newInspection(input, checklist)
  expect(inspectionSchema.parse(draft).status).toBe('Draft')
  expect(() => transition(draft, 'Approved')).toThrow()
  const review = transition(transition(draft, 'Documents Uploaded'), 'Awaiting Review')
  expect(() => transition(review, 'Corrections Required')).toThrow()
  const rejected = transition(review, 'Corrections Required', 'Clarify the SKU')
  expect(rejected.audit.at(-1)).toMatchObject({ actor: 'Casey', before: 'Awaiting Review', after: 'Corrections Required', reason: 'Clarify the SKU' })
})

it('shows a recorded correction without changing the stored extraction', () => {
  const draft = newInspection(input, checklist)
  const field = extraction.fields[0]
  const updated = audit({ ...draft, documents: [{ id: 'invoice', name: 'invoice.pdf', kind: 'Invoice', mime: 'application/pdf', size: 120,
    addedAt: draft.createdAt, rotation: 0, grayscale: false, contrast: false, extractions: [extraction] }],
    corrections: { [fieldId(field)]: { ...field, value: 'INV-102', method: 'manual', review: 'Accepted' } } }, 'Field corrected')
  expect(effectiveFields(updated)[0].value).toBe('INV-102')
  expect(updated.documents[0].extractions[0].fields[0].value).toBe('INV-101')
})

it('permits only real source signatures and safely exports text', () => {
  expect(detectMime(new TextEncoder().encode('%PDF-1.7'))).toBe('application/pdf')
  expect(detectMime(new TextEncoder().encode('<script>'))).toBeUndefined()
  expect(safeName('../.invoice.pdf')).toBe('_.invoice.pdf')
  expect(safeCell('  =1+1')).toBe("'  =1+1")
})

it('rejects invented or out-of-bounds OCR region coordinates', () => {
  expect(extractionSchema.safeParse({ ...extraction, pages: [{ page: 1, text: 'Label', regions: [
    { text: 'Label', confidence: 90, points: [[0, 0], [0.3, 0], [0.3, 0.2], [0, 0.2]] },
  ] }] }).success).toBe(true)
  expect(extractionSchema.safeParse({ ...extraction, pages: [{ page: 1, text: 'Label', regions: [
    { text: 'Label', confidence: 90, points: [[-1, 0], [0.3, 0], [0.3, 0.2], [0, 0.2]] },
  ] }] }).success).toBe(false)
})

