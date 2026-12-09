import { z } from 'zod'

export const statuses = ['Draft', 'Documents Uploaded', 'Processing', 'Awaiting Review', 'Corrections Required', 'Approved', 'Archived'] as const
export const categories = ['General consumer goods', 'Cosmetic packaging', 'Food packaging', 'Electrical product labels'] as const
export const kinds = ['Invoice', 'Product', 'Artwork', 'Supporting'] as const
export const methods = ['pdf-text', 'ocr', 'gemini', 'manual', 'fixture'] as const
export const fieldStates = ['extracted', 'missing', 'unreadable', 'inferred'] as const
export const decision = z.enum(['Pending', 'Accepted', 'Rejected'])
export const severity = z.enum(['Minor', 'Major', 'Critical'])
export const outcomes = ['Pass', 'Fail', 'Missing', 'Unreadable', 'Requires Review', 'Not Applicable'] as const
export const operators = ['present', 'exact', 'ignore-case', 'range', 'date', 'date-order', 'min-length', 'language', 'pattern', 'allowed', 'compare', 'conditional'] as const

export const invoiceKeys = ['invoiceNumber', 'invoiceDate', 'supplier', 'supplierAddress', 'client', 'clientAddress', 'currency', 'subtotal', 'tax', 'taxRate', 'grandTotal', 'origin'] as const
export const itemKeys = ['productName', 'description', 'sku', 'model', 'brand', 'quantity', 'unitPrice', 'lineTotal', 'netQuantity', 'origin', 'manufacturer', 'batch'] as const
export const productKeys = ['productName', 'brand', 'model', 'sku', 'netQuantity', 'origin', 'manufacturer', 'importer', 'ingredients', 'batch', 'manufactureDate', 'expiryDate', 'warnings', 'instructions', 'storage', 'barcode', 'marks', 'english', 'arabic'] as const
export const labels: Record<string, string> = {
  invoiceNumber: 'Invoice number', invoiceDate: 'Invoice date', supplier: 'Supplier', supplierAddress: 'Supplier address',
  client: 'Client', clientAddress: 'Client address', currency: 'Currency', subtotal: 'Subtotal', tax: 'Tax', taxRate: 'Tax rate', grandTotal: 'Grand total',
  productName: 'Product name', description: 'Description', sku: 'SKU', model: 'Model', brand: 'Brand', quantity: 'Quantity',
  unitPrice: 'Unit price', lineTotal: 'Line total', netQuantity: 'Net quantity', origin: 'Country of origin', manufacturer: 'Manufacturer',
  importer: 'Importer', ingredients: 'Ingredients', batch: 'Batch number', manufactureDate: 'Manufacturing date', expiryDate: 'Expiry date',
  warnings: 'Safety warnings', instructions: 'Usage instructions', storage: 'Storage instructions', barcode: 'Barcode',
  marks: 'Visible certification markings', english: 'English text', arabic: 'Arabic text',
}
const id = z.string().min(1).max(100)
const short = z.string().max(500)
const timestamp = z.iso.datetime()
export const evidenceSchema = z.object({
  key: id,
  value: z.string().max(5000).nullable(),
  state: z.enum(fieldStates),
  page: z.number().int().positive().nullable(),
  evidence: z.string().max(2500),
  line: z.number().int().positive().max(500).nullable(),
})
export const extractedFieldSchema = evidenceSchema.extend({
  documentId: id, method: z.enum(methods), review: decision,
  translated: z.string().max(8000).optional(),
  confidence: z.number().min(0).max(100).optional(),
})
export const regionSchema = z.object({ text: z.string(), confidence: z.number().min(0).max(100),
  points: z.array(z.tuple([z.number().min(0).max(1), z.number().min(0).max(1)])).length(4) })
export type Region = z.infer<typeof regionSchema>
export const pageSchema = z.object({ page: z.number().int().positive(), text: z.string().max(100000),
  confidence: z.number().min(0).max(100).optional(), regions: z.array(regionSchema).max(1000).optional() })
export const extractionSchema = z.object({
  version: z.literal(1),
  documentId: id,
  method: z.enum(methods),
  fields: z.array(extractedFieldSchema).max(6500),
  pages: z.array(pageSchema).max(100),
  durationMs: z.number().nonnegative(),
  error: short.optional(),
})
export const ruleSchema = z.object({
  id, name: short.min(1), description: short, category: z.enum(categories),
  field: id, operator: z.enum(operators), expected: short, secondary: short,
  severity, jurisdiction: short, source: short.min(1), version: short.min(1),
  effectiveDate: z.union([z.iso.date(), z.literal('')]), evidence: short,
  illustrative: z.boolean(),
})
export const checklistSchema = z.object({ id, name: short.min(1), rules: z.array(ruleSchema).min(1).max(150) })
  .refine(data => new Set(data.rules.map(rule => rule.id)).size === data.rules.length, 'Rule identifiers must be unique')
export const findingSchema = z.object({
  id: z.string().min(1).max(500), rule: short, field: id, severity, outcome: z.enum(outcomes),
  left: z.string().nullable(), right: z.string().nullable(),
  evidence: z.string(), recommendation: z.string(), recommendationAr: z.string(),
  decision, override: z.object({ outcome: z.enum(outcomes), reason: short.min(1) }).optional(),
})
const documentSchema = z.object({
  id, name: short.min(1), kind: z.enum(kinds),
  mime: z.enum(['application/pdf', 'image/jpeg', 'image/png']),
  size: z.number().int().positive().max(20 * 1024 * 1024),
  addedAt: timestamp, rotation: z.number().int().min(0).max(270), grayscale: z.boolean(), contrast: z.boolean(),
  extractions: z.array(extractionSchema).max(100),
})
export const auditSchema = z.object({
  at: timestamp, actor: short, action: short, reason: short, before: z.unknown().optional(), after: z.unknown().optional(),
})
export const inspectionSchema = z.object({
  version: z.literal(1), id, reference: short.min(1), client: short, supplier: short, category: z.enum(categories),
  date: z.iso.date(), reviewer: short, status: z.enum(statuses), checklistId: id, rules: z.array(ruleSchema).max(150),
  synthetic: z.boolean(), createdAt: timestamp, updatedAt: timestamp,
  documents: z.array(documentSchema).max(50), corrections: z.record(z.string(), extractedFieldSchema),
  findings: z.array(findingSchema).max(20000), audit: z.array(auditSchema),
  comments: z.array(z.object({ at: timestamp, author: short, text: z.string().min(1).max(4000) })),
  manualMinutes: z.number().min(0).max(100000).nullable(),
})
export type Inspection = z.infer<typeof inspectionSchema>
export type Status = Inspection['status']
export type Category = Inspection['category']
export type DocumentRecord = z.infer<typeof documentSchema>
export type DocumentKind = DocumentRecord['kind']
export type Extraction = z.infer<typeof extractionSchema>
export type Field = z.infer<typeof extractedFieldSchema>
export type Evidence = z.infer<typeof evidenceSchema>
export type Rule = z.infer<typeof ruleSchema>
export type Finding = z.infer<typeof findingSchema>
export type Checklist = z.infer<typeof checklistSchema>
export type Audit = z.infer<typeof auditSchema>

