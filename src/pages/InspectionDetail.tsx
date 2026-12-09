import { useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Archive, ArrowLeft, Check, Copy, Download, FileText, ScanLine, Trash2, Upload } from 'lucide-react'
import { kinds, labels, outcomes, productKeys, type DocumentKind, type DocumentRecord, type Extraction, type Field, type Finding, type Inspection, type Status } from '../../shared/schemas/domain'
import { Badge, Empty, PageHeader, Panel } from '../components/ui'
import { FindingAdvice } from '../components/FindingAdvice'
import { DocumentView } from '../components/DocumentView'
import { ReportActions } from '../components/ReportActions'
import { canApprove, audit, effectiveFields, fieldId, newInspection, transition } from '../features/engine'
import { errorMessage, useWorkspace } from '../hooks/workspace'
import { downloadJSON } from '../services/download'
import { jsonBody, request } from '../services/api'
import { advisoryResult } from '../../shared/schemas/advice'
import { extractDocument, makeDocument, type ProcessingOptions } from '../services/processing'
import { repository } from '../storage/repository'
import { InspectionForm, Stepper, stepTabs, type StepTab } from './Inspections'

export default function DetailRoute() {
  const { id } = useParams()
  const { records } = useWorkspace()
  const record = records.find(item => item.id === id)
  if (!record) return <Empty title="Inspection unavailable" description="The inspection could not be found in this browser."><Link className="button secondary" to="/inspections">Open inspections</Link></Empty>
  return <InspectionDetail key={record.id} record={record}/>
}

function InspectionDetail({ record }: { record: Inspection }) {
  const { checklists, refresh, notify } = useWorkspace()
  const [params, setParams] = useSearchParams()
  const navigate = useNavigate()
  const selectedTab = params.get('tab') as StepTab
  const tab = stepTabs.includes(selectedTab) ? selectedTab : 'details'
  const [busy, setBusy] = useState(false)
  const [selected, setSelected] = useState('')
  const [progress, setProgress] = useState<Record<string, string>>({})
  const [options, setOptions] = useState<ProcessingOptions>({ language: 'eng+ara', mode: 'local', consent: false })
  const [kind, setKind] = useState<DocumentKind>('Artwork')
  const [invoiceKind, setInvoiceKind] = useState<'Invoice' | 'Supporting'>('Invoice')
  const editable = !['Processing', 'Approved', 'Archived'].includes(record.status)
  const fields = effectiveFields(record)
  const docs = tab === 'invoices' ? record.documents.filter(item => ['Invoice', 'Supporting'].includes(item.kind))
    : tab === 'artwork' ? record.documents.filter(item => item.kind !== 'Invoice') : record.documents
  const document = docs.find(item => item.id === (selected || params.get('doc'))) ?? docs[0]
  const go = (next: StepTab) => { setSelected(''); setParams({ tab: next }) }

  async function work(run: () => Promise<void>) {
    if (busy) return
    setBusy(true)
    try { await run() } catch (error) { notify(errorMessage(error), true) }
    finally { setBusy(false) }
  }
  async function save(value: Inspection, files?: Map<string, Blob>) {
    await repository.save(value, files, record.updatedAt)
    await refresh()
  }
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const input = event.currentTarget
    const files = Array.from(input.files ?? [])
    input.value = ''
    if (!files.length) return
    await work(async () => {
      const additions = new Map<string, Blob>()
      const errors: string[] = []
      let next = record
      for (const file of files) {
        try {
          if (next.documents.length >= 50) throw new Error('Inspection limit is 50 documents.')
          const doc = await makeDocument(file, tab === 'invoices' ? invoiceKind : kind)
          additions.set(doc.id, file)
          next = audit({ ...next, documents: [...next.documents, doc] }, 'Document added', '', undefined, doc.name)
        } catch (error) { errors.push(file.name + ' · ' + errorMessage(error)) }
      }
      if (additions.size) {
        if (next.status === 'Draft') next = transition(next, 'Documents Uploaded')
        await save(next, additions)
        setSelected([...additions.keys()][0])
      }
      notify([additions.size + ' document(s) added.', ...errors].join(' '), errors.length > 0)
    })
  }
  async function processDocuments() {
    await work(async () => {
      if (!record.documents.length) throw new Error('Upload at least one document before processing.')
      if (options.mode !== 'local' && !options.consent) throw new Error('Consent is required before sending these documents to Gemini.')
      let current = await repository.save(transition(record, 'Processing'), undefined, record.updatedAt)
      await refresh()
      try {
        const processed: DocumentRecord[] = []
        for (const doc of current.documents) {
          const update = (message: string) => setProgress(previous => ({ ...previous, [doc.id]: message }))
          if (doc.extractions.length >= 99) {
            processed.push(doc)
            update('Run history limit reached')
            continue
          }
          const started = performance.now()
          let results: Extraction[]
          try {
            update(options.mode === 'local' ? 'Reading source with the local backend' : 'Processing with Gemini')
            results = await extractDocument(record.id, doc, options)
          } catch (error) {
            results = [{ version: 1, documentId: doc.id, method: options.mode === 'gemini' ? 'gemini' : doc.mime === 'application/pdf' ? 'pdf-text' : 'ocr',
              durationMs: performance.now() - started, pages: [], fields: [], error: errorMessage(error).slice(0, 500) }]
          }
          update(results.some(result => result.error) ? 'Completed with errors' : 'Completed')
          processed.push({ ...doc, extractions: [...doc.extractions, ...results] })
          const revision = current.updatedAt
          current = audit({ ...current, documents: [...processed, ...current.documents.slice(processed.length)] }, 'Document processed', '',
            doc.name, results.map(result => ({ method: result.method, error: result.error, durationMs: result.durationMs })))
          current = await repository.save(current, undefined, revision)
        }
        const revision = current.updatedAt
        current = transition(current, 'Awaiting Review')
        await repository.save(current, undefined, revision)
        await refresh()
        notify('Processing finished. Review the evidence and any per-file errors.')
        go('validate')
      } catch (error) {
        const revision = current.updatedAt
        await repository.save(transition(current, 'Documents Uploaded', 'Processing interrupted'), undefined, revision).catch(() => undefined)
        await refresh()
        throw error
      }
    })
  }
  const changeStatus = (status: Status, reason?: string) => void work(async () => {
    await save(transition(record, status, reason))
    notify('Inspection moved to ' + status + '.')
  })
  async function setField(field: Field, value: string | null, reason: string, action: 'correct' | 'accept' | 'reject' | 'unreadable') {
    await work(async () => {
      if (!reason.trim()) throw new Error('Enter a reason for this review action.')
      const isCorrection = action === 'correct' || action === 'unreadable'
      const next: Field = isCorrection
        ? { ...field, value, state: action === 'unreadable' ? 'unreadable' : value ? 'extracted' : 'missing', method: 'manual', review: 'Accepted', confidence: undefined }
        : { ...field, review: action === 'accept' ? 'Accepted' : 'Rejected' }
      const updated = audit({ ...record, corrections: { ...record.corrections, [fieldId(next)]: next } },
        isCorrection ? 'Field corrected' : 'Field reviewed', reason, field, next)
      await save(updated)
      notify('Field review saved.')
    })
  }
  async function setFinding(finding: Finding, action: 'accept' | 'reject' | 'override' | 'reset', reason: string, forced: Finding['outcome']) {
    await work(async () => {
      if (['reject', 'override'].includes(action) && !reason.trim()) throw new Error('Document the reason for this decision.')
      const replacement = { ...finding, decision: action === 'reject' ? 'Rejected' as const : action === 'reset' ? 'Pending' as const : 'Accepted' as const,
        override: action === 'override' ? { outcome: forced, reason } : undefined }
      await save(audit({ ...record, findings: record.findings.map(row => row.id === finding.id ? replacement : row) },
        action === 'override' ? 'Finding overridden' : 'Finding reviewed', reason, finding, replacement))
    })
  }
  const isUpload = tab === 'invoices' || tab === 'artwork'
  return <>
    <Link className="back-link" to="/inspections"><ArrowLeft size={16}/> Inspections</Link>
    <PageHeader title={record.reference} description={record.client + ' · ' + record.category}><Badge value={record.status}/>{record.synthetic && <span className="demo-chip">Synthetic demo</span>}</PageHeader>
    <Stepper record={record} active={tab}/>
    {tab === 'details' && <>
      <Panel title="Inspection details">
        {editable ? <InspectionForm key={record.updatedAt} record={record} busy={busy} action="Save details" submit={(values, checklistId) => work(async () => {
          if (!values.client || !values.supplier) throw new Error('Client and supplier are required.')
          const checklist = checklists.find(item => item.id === checklistId)
          const next = { ...record, ...values, checklistId, rules: checklistId === record.checklistId ? record.rules : checklist?.rules ?? record.rules }
          await save(audit(next, 'Inspection updated', '',
            { client: record.client, supplier: record.supplier, reviewer: record.reviewer, category: record.category, date: record.date, checklistId: record.checklistId },
            { ...values, checklistId }))
          notify('Inspection details saved.')
        })}/> : <dl className="fact-list"><div><dt>Supplier</dt><dd>{record.supplier}</dd></div><div><dt>Reviewer</dt><dd>{record.reviewer || 'Unassigned'}</dd></div><div><dt>Inspection date</dt><dd>{record.date}</dd></div></dl>}
      </Panel>
      <Panel title="Record actions"><div className="form-body actions wrap">
        <button className="button secondary" onClick={() => downloadJSON(record.reference + '.json', record)}><Download size={17}/> Export JSON</button>
        <button className="button secondary" disabled={busy} onClick={() => void work(async () => {
          const { client, supplier, date, reviewer, category } = record
          const copy = newInspection({ client, supplier, date, reviewer, category }, { id: record.checklistId, name: record.checklistId, rules: record.rules })
          const files = new Map<string, Blob>()
          const documents: DocumentRecord[] = []
          for (const doc of record.documents) {
            const blob = await repository.blob(doc.id)
            if (!blob) throw new Error('A source file is unavailable.')
            const id = crypto.randomUUID()
            files.set(id, blob)
            documents.push({ ...doc, id, addedAt: copy.createdAt, extractions: [] })
          }
          const draft = audit({ ...copy, documents, synthetic: record.synthetic }, 'Inspection duplicated', '', record.reference, copy.reference)
          await repository.save(documents.length ? transition(draft, 'Documents Uploaded') : draft, files)
          await refresh()
          navigate('/inspections/' + copy.id)
        })}><Copy size={17}/> Duplicate inspection</button>
        {record.status !== 'Archived' && record.status !== 'Processing' && <button className="button secondary" disabled={busy} onClick={() => changeStatus('Archived')}><Archive size={17}/> Archive</button>}
        <button className="button danger" disabled={busy || record.status === 'Processing'} onClick={() => {
          if (window.confirm('Delete this inspection and all its local source files?')) void work(async () => { await repository.remove(record.id); await refresh(); navigate('/inspections') })
        }}><Trash2 size={17}/> Delete inspection</button>
      </div></Panel>
    </>}
    {isUpload && <>
      <Panel title={tab === 'invoices' ? 'Commercial invoices and supporting sources' : 'Product images and artwork'} description="PDF, JPEG, and PNG · Up to 20 MiB each">
        <div className="form-body">
          {editable && <div className="upload-area">
            <Upload size={25}/><strong>Add {tab === 'invoices' ? 'commercial invoices' : 'product or supporting documents'}</strong>
            {tab === 'invoices' && <label>Invoice document type<select value={invoiceKind} onChange={event => setInvoiceKind(event.target.value as 'Invoice' | 'Supporting')}>
              <option>Invoice</option><option>Supporting</option></select></label>}
            {tab === 'artwork' && <label>Document type<select value={kind} onChange={event => setKind(event.target.value as DocumentKind)}>{kinds.filter(item => item !== 'Invoice').map(item => <option key={item}>{item}</option>)}</select></label>}
            <input type="file" aria-label={tab === 'invoices' ? 'Upload invoices' : 'Upload artwork'} accept="application/pdf,image/jpeg,image/png,.pdf,.jpg,.jpeg,.png" multiple disabled={busy} onChange={event => void upload(event)}/>
          </div>}
          {docs.length ? <div className="split-grid">
            <ul className="document-list">{docs.map(doc => <li key={doc.id}>
              <button className={'doc-pick ' + (document?.id === doc.id ? 'selected' : '')} onClick={() => setSelected(doc.id)}><FileText size={18}/><span><strong>{doc.name}</strong><small>{doc.kind} · {Math.ceil(doc.size / 1024)} KB</small></span></button>
              {editable && <button className="icon-button" aria-label={'Remove ' + doc.name} disabled={busy} onClick={() => void work(async () => {
                if (!window.confirm('Remove this source file from the inspection?')) return
                const corrections = Object.fromEntries(Object.entries(record.corrections).filter(([, field]) => field.documentId !== doc.id))
                await save(audit({ ...record, documents: record.documents.filter(row => row.id !== doc.id), corrections }, 'Document removed', '', doc.name))
              })}><Trash2 size={16}/></button>}
            </li>)}</ul>
            {document && <DocumentView key={document.id} item={document} update={editable && !busy ? next => void work(() => save(audit({
              ...record, documents: record.documents.map(doc => doc.id === next.id ? next : doc),
            }, 'Preprocessing updated', '', { rotation: document.rotation, grayscale: document.grayscale, contrast: document.contrast },
            { rotation: next.rotation, grayscale: next.grayscale, contrast: next.contrast }))) : undefined}/>}
          </div> : <Empty title="No documents added" description="Add source files to preview them here."/>}
          <button className="button primary" onClick={() => go(tab === 'invoices' ? 'artwork' : 'checklist')}>Continue to {tab === 'invoices' ? 'artwork' : 'checklist'}</button>
        </div>
      </Panel>
    </>}
    {tab === 'checklist' && <Panel title="Inspection checklist" description="Each inspection keeps a snapshot of its selected rules.">
      <div className="form-body">
        <label>Selected checklist<select disabled={!editable || busy} value={record.checklistId} onChange={event => {
          const value = checklists.find(item => item.id === event.target.value)
          if (value) void work(() => save(audit({ ...record, checklistId: value.id, rules: value.rules }, 'Checklist changed', '', record.checklistId, value.id)))
        }}>
          {!checklists.some(item => item.id === record.checklistId) && <option value={record.checklistId}>Saved checklist snapshot</option>}
          {checklists.filter(item => item.rules.some(rule => rule.category === record.category)).map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <ul className="rule-preview">{record.rules.filter(rule => rule.category === record.category).map(rule => <li key={rule.id}><strong>{rule.name}</strong><span>{rule.severity} · {rule.operator} · {rule.illustrative ? 'Illustrative' : rule.source}</span></li>)}</ul>
        <button className="button primary" onClick={() => go('extract')}>Continue to extraction</button>
      </div>
    </Panel>}
    {tab === 'validate' && <Panel title="Validation results" description="Python reconciles source evidence with the selected checklist and invoice checks.">
      <div className="form-body">
        <p>{record.findings.length} checks · {record.findings.filter(row => !['Pass', 'Not Applicable'].includes(row.override?.outcome ?? row.outcome)).length} need attention</p>
        <div className="actions wrap">
          <button className="button secondary" disabled={!editable || busy || !docs.length || record.status === 'Draft'} onClick={() => void work(async () => {
            await repository.validate(record.id); await refresh(); notify('Validation results updated.')
          })}>Run validation</button>
          <button className="button primary" onClick={() => go('review')}>Review results</button>
        </div>
      </div>
    </Panel>}
    {tab === 'extract' && <Panel title="Extract and validate" description="Documents are processed sequentially. Each file retains its own results and errors.">
      <div className="form-body">
        <div className="form-grid">
          <label>Extraction method<select value={options.mode} onChange={event => setOptions({ ...options, mode: event.target.value as ProcessingOptions['mode'] })} disabled={busy || !editable}>
            <option value="local">Native PDF text and local OCR</option><option value="gemini">Gemini multimodal</option><option value="compare">Hybrid · local and Gemini</option>
          </select></label>
          <label>OCR languages<select value={options.language} onChange={event => setOptions({ ...options, language: event.target.value as ProcessingOptions['language'] })} disabled={busy || !editable}>
            <option value="eng+ara">English + Arabic</option><option value="eng">English</option><option value="ara">Arabic</option>
          </select></label>
        </div>
        {options.mode !== 'local' && <div className="callout warning">
          <p>Live processing sends original documents to Google Gemini. Use files you are authorized to share. Maximum 8 MiB per file.</p>
          <label className="checkbox"><input type="checkbox" checked={options.consent} onChange={event => setOptions({ ...options, consent: event.target.checked })}/> I consent to sending these documents to Gemini.</label>
        </div>}
        <ul className="rule-preview" aria-live="polite">{docs.map(doc => {
          const last = doc.extractions.at(-1)
          return <li key={doc.id}><strong>{doc.name}</strong><span>{progress[doc.id] ?? (last?.error || (last ? 'Processed with ' + last.method : 'Ready'))}</span></li>
        })}</ul>
        <div className="actions wrap">
          <button className="button primary" disabled={!editable || busy || !docs.length} onClick={() => void processDocuments()}><ScanLine size={17}/>{busy ? 'Processing…' : 'Process documents'}</button>
          {record.status === 'Processing' && !busy && <button className="button secondary" onClick={() => changeStatus('Documents Uploaded', 'Interrupted process reset by reviewer')}>Recover interrupted run</button>}
          {record.findings.length > 0 && <button className="button secondary" onClick={() => go('review')}>Open review</button>}
        </div>
      </div>
    </Panel>}
    {tab === 'review' && <>
      <Panel title="Source evidence" description="Compare original documents with extracted fields and preserve reviewer edits.">
        <div className="form-body">
          {docs.length > 0 && <label>Source document<select value={document?.id ?? ''} onChange={event => setSelected(event.target.value)}>{docs.map(doc => <option value={doc.id} key={doc.id}>{doc.name}</option>)}</select></label>}
          {document ? <div className="split-grid review-split">
            <DocumentView key={document.id} item={document} regions={[...document.extractions].reverse().find(run => run.pages.some(page => page.regions?.length))?.pages[0]?.regions}/>
            <div>
              {fields.filter(field => field.documentId === document.id).length ? <div className="extracted-list">{fields.filter(field => field.documentId === document.id).map(field =>
                <FieldEditor key={fieldId(field) + ':' + field.value + ':' + field.review} field={field} disabled={!editable || busy} save={setField}
                  translate={(value, reason) => work(async () => {
                    const next = { ...field, translated: value }
                    await save(audit({ ...record, corrections: { ...record.corrections, [fieldId(field)]: next } }, 'Translation saved', reason, field, next))
                  })}/>)}</div>
                : <Empty title="No extracted fields" description="Process this document to populate evidence."/>}
            </div>
          </div> : <Empty title="No source documents" description="Upload and process a document to review its evidence."/>}
          {document?.extractions.length ? <div className="evidence-runs">{[...document.extractions].reverse().map((run, index) => <details key={index}>
            <summary>{run.method} · {run.method === 'fixture' ? 'synthetic fixture' : (run.durationMs / 1000).toFixed(2) + ' s'}{run.error ? ' · Error' : ''}</summary>
            {run.error ? <p role="alert">{run.error}</p> : <>
              <div className="table-scroll"><table><thead><tr><th>Field</th><th>Original value</th><th>State</th><th>Page</th></tr></thead>
                <tbody>{run.fields.filter(field => field.state !== 'missing').map((field, position) => <tr key={position}><td>{labels[field.key] ?? field.key}{field.line ? ' · line ' + field.line : ''}</td><td dir="auto">{field.value ?? '—'}</td><td>{field.state}</td><td>{field.page ?? '—'}</td></tr>)}</tbody></table></div>
              {run.pages.map(page => <div key={page.page} className="transcript"><strong>Page {page.page}{page.confidence === undefined ? '' : ' · OCR confidence ' + page.confidence.toFixed(1) + '%'}</strong><pre dir="auto">{page.text || 'No readable text.'}</pre></div>)}
            </>}
          </details>)}</div> : null}
        </div>
      </Panel>
      <Panel title="Recorded inspection fields" description="Record measured quantities and observations supplied by a reviewer.">
        <div className="form-body">
          {fields.filter(field => field.documentId === 'inspection').map(field => <FieldEditor key={fieldId(field) + field.value} field={field} disabled={!editable || busy} save={setField}/>)}
          {editable && <form className="form-grid manual-form" onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault()
            const form = event.currentTarget
            const formData = new FormData(form)
            void setField({ key: String(formData.get('field')), documentId: 'inspection', page: null, line: null, value: null,
              state: 'missing', evidence: String(formData.get('reason')).trim(), method: 'manual', review: 'Pending' },
            String(formData.get('value')).trim() || null, String(formData.get('reason')).trim(), 'correct')
          }}><label>Field<select name="field">{['quantity', ...productKeys].map(key => <option key={key} value={key}>{labels[key]}</option>)}</select></label>
            <label>Observed value<input name="value" required maxLength={5000}/></label><label>Source or measurement note<input name="reason" required maxLength={500}/></label>
            <button className="button secondary" disabled={busy}>Record value</button></form>}
        </div>
      </Panel>
      <Panel title="Checklist and discrepancies" description="Review each result against the source. Recommendations require reviewer verification." actions={editable && record.documents.length > 0 && <button className="button secondary" disabled={busy} onClick={() => void work(async () => {
        await repository.validate(record.id)
        await refresh()
      })}>Run validation</button>}>
        <div className="form-body">
          {record.findings.length ? <>
            {editable && record.findings.some(row => row.decision === 'Pending' && ['Pass', 'Not Applicable'].includes(row.outcome)) && <button className="button secondary" disabled={busy} onClick={() => void work(async () => {
              const reviewed = record.findings.filter(row => row.decision === 'Pending' && ['Pass', 'Not Applicable'].includes(row.outcome)).map(row => row.id)
              await save(audit({ ...record, findings: record.findings.map(row => reviewed.includes(row.id) ? { ...row, decision: 'Accepted' } : row) }, 'Finding reviewed', 'Reviewer confirmed passing and not applicable findings', reviewed.map(id => ({ id, decision: 'Pending' })), reviewed.map(id => ({ id, decision: 'Accepted' }))))
            })}><Check size={17}/> Accept passing findings</button>}
            <div className="table-scroll"><table><thead><tr><th>Rule / field</th><th>Invoice or source value</th><th>Product or expected value</th><th>Finding</th><th>Review</th></tr></thead>
              <tbody>{record.findings.map(finding => <tr key={finding.id}>
                <td><strong>{finding.rule}</strong><small className="cell-note">{labels[finding.field] ?? finding.field} · {finding.severity}</small>{finding.evidence && <details><summary>Evidence</summary><p dir="auto">{finding.evidence}</p></details>}</td>
                <td dir="auto">{finding.left ?? '—'}</td><td dir="auto">{finding.right ?? '—'}</td>
                <td><Badge value={finding.override?.outcome ?? finding.outcome}/>{finding.recommendation && <details><summary>Recommendation</summary><p>{finding.recommendation}</p><p dir="rtl" lang="ar">{finding.recommendationAr}</p>{editable && <FindingAdvice finding={finding}/>}</details>}</td>
                <td><Badge value={finding.decision}/>{finding.override && <small className="cell-note">Override · {finding.override.reason}</small>}
                  {editable && <FindingEditor finding={finding} busy={busy} save={setFinding}/>}</td>
              </tr>)}</tbody>
            </table></div>
          </> : <Empty title="No findings to review" description="Run document extraction or validation to populate this checklist."/>}
        </div>
      </Panel>
      <button className="button primary" onClick={() => go('approval')}>Continue to approval</button>
    </>}
    {tab === 'approval' && <>
      <Panel title="Review and approval">
        <div className="form-body">
          {record.comments.map((comment, index) => <div className="callout" key={index}><strong>{comment.author} · {new Date(comment.at).toLocaleString()}</strong><p>{comment.text}</p></div>)}
          {editable && <form onSubmit={event => {
            event.preventDefault()
            const data = new FormData(event.currentTarget)
            const note = String(data.get('note')).trim()
            const minutes = String(data.get('minutes')).trim()
            const action = (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') ?? 'comment'
            if (action === 'corrections') { changeStatus('Corrections Required', note); return }
            if (!note && !minutes) { notify('Enter a comment or a measured preparation time.', true); return }
            void work(async () => {
              const at = new Date().toISOString()
              const next = { ...record, comments: note ? [...record.comments, { at, author: record.reviewer || 'Local reviewer', text: note }] : record.comments,
                manualMinutes: minutes ? Number(minutes) : record.manualMinutes }
              await save(audit(next, 'Review note saved', note, record.manualMinutes, next.manualMinutes))
            })
          }} className="form-body nested-form">
            <label>Reviewer comment or correction request<textarea name="note" maxLength={4000} rows={3}/></label>
            <label>Measured manual baseline (minutes)<input type="number" name="minutes" min="0" max="100000" step="0.01" defaultValue={record.manualMinutes ?? ''}/></label>
            <div className="actions wrap">
              <button className="button secondary" value="comment" disabled={busy}>Save review note</button>
              {record.status === 'Awaiting Review' && <button className="button secondary" value="corrections" disabled={busy}>Request corrections</button>}
              <button className="button primary" type="button" disabled={busy || !canApprove(record)} onClick={() => changeStatus('Approved', 'Reviewer approved the inspection and its recorded findings')}><Check size={17}/> Approve inspection</button>
            </div>
          </form>}
          <details><summary>Audit history ({record.audit.length})</summary><ul className="rule-preview">{[...record.audit].reverse().map((event, index) => <li key={index}><div>
            <strong>{event.action}</strong><small className="cell-note">{new Date(event.at).toLocaleString()} · {event.actor}</small>
            {event.reason && <p>{event.reason}</p>}{(event.before !== undefined || event.after !== undefined) && <details><summary>Previous and new values</summary><pre>{JSON.stringify({ before: event.before, after: event.after }, null, 2)}</pre></details>}
          </div></li>)}</ul></details>
          <button className="button secondary" onClick={() => go('package')}>Continue to reports</button>
        </div>
      </Panel>
    </>}
    {tab === 'package' && <Panel title="Documentation package" description="Download inspection reports and original evidence."><ReportActions record={record}/></Panel>}
  </>
}

function FieldEditor({ field, disabled, save, translate }: {
  field: Field; disabled: boolean
  save: (field: Field, value: string | null, reason: string, action: 'correct' | 'accept' | 'reject' | 'unreadable') => Promise<void>
  translate?: (text: string, reason: string) => Promise<void>
}) {
  return <details className="field-editor">
    <summary><span><strong>{labels[field.key] ?? field.key}{field.line ? ' · line ' + field.line : ''}</strong><small dir="auto">{field.value ?? field.state}</small></span><Badge value={field.review}/></summary>
    <p className="muted">{field.method} · {field.page ? 'Page ' + field.page : 'Page unavailable'} · {field.state}
      {field.confidence === undefined ? '' : ' · OCR confidence ' + field.confidence.toFixed(1) + '%'}</p>
    {field.evidence && <blockquote dir="auto">{field.evidence}</blockquote>}
    {field.translated && <p>English translation · {field.translated}</p>}
    {!disabled && <form onSubmit={event => {
      event.preventDefault()
      const input = new FormData(event.currentTarget)
      const action = String(input.get('action')) as 'correct' | 'accept' | 'reject' | 'unreadable'
      void save(field, action === 'unreadable' ? null : String(input.get('value')).trim() || null, String(input.get('reason')).trim(), action)
    }} className="form-body nested-form">
      <label>Review action<select name="action"><option value="correct">Correct value</option><option value="accept">Accept extraction</option><option value="reject">Reject extraction</option><option value="unreadable">Mark unreadable</option></select></label>
      <label>Corrected value<textarea name="value" defaultValue={field.value ?? ''} maxLength={5000} dir="auto" rows={2}/></label>
      <label>Reason<input name="reason" required maxLength={500}/></label>
      <button className="button secondary">Save field review</button>
    </form>}
    {!disabled && field.value && translate && /\p{Script=Arabic}/u.test(field.value) &&
      <TranslationEditor text={field.value} save={translate} />}
  </details>
}

function TranslationEditor({ text, save }: { text: string; save: (text: string, reason: string) => Promise<void> }) {
  const [busy, setBusy] = useState(false)
  const [translated, setTranslated] = useState('')
  const [error, setError] = useState('')
  return <details><summary>English translation</summary>
    <form className="form-body nested-form" onSubmit={async event => {
      event.preventDefault()
      setBusy(true)
      setError('')
      try {
        const response = await request('/advice', { ...jsonBody('POST', { task: 'translate', text: text.slice(0, 4000), consent: true }),
          signal: AbortSignal.timeout(55_000) })
        setTranslated(advisoryResult.parse((await response.json()).advice).english)
      } catch (cause) { setError(errorMessage(cause)) }
      finally { setBusy(false) }
    }}>
      <label className="checkbox"><input type="checkbox" required/> I consent to sending this field text to Google Gemini.</label>
      <button className="button secondary" disabled={busy}>Translate with Gemini</button>
      {error && <p role="alert">{error}</p>}
    </form>
    {translated && <form className="form-body nested-form" onSubmit={event => {
      event.preventDefault()
      const reason = String(new FormData(event.currentTarget).get('reason')).trim()
      if (reason && translated.trim()) void save(translated.trim(), reason)
    }}>
      <label>Review the English translation<textarea maxLength={8000} rows={3} required value={translated} onChange={event => setTranslated(event.target.value)}/></label>
      <label>Translation review note<input name="reason" required maxLength={500}/></label>
      <button className="button secondary">Save translation</button>
    </form>}
  </details>
}

function FindingEditor({ finding, busy, save }: { finding: Finding; busy: boolean; save: (finding: Finding, action: 'accept' | 'reject' | 'override' | 'reset', reason: string, forced: Finding['outcome']) => Promise<void> }) {
  return <details><summary>Review result</summary><form className="form-body nested-form" onSubmit={event => {
    event.preventDefault()
    const input = new FormData(event.currentTarget)
    void save(finding, String(input.get('action')) as 'accept' | 'reject' | 'override' | 'reset', String(input.get('reason')), String(input.get('outcome')) as Finding['outcome'])
  }}><label>Decision<select name="action"><option value="accept">Accept finding</option><option value="reject">Reject finding</option><option value="override">Override finding</option><option value="reset">Reset review</option></select></label>
    <label>Outcome for override<select name="outcome" defaultValue={finding.outcome}>{outcomes.map(value => <option key={value}>{value}</option>)}</select></label>
    <label>Reason<input name="reason" maxLength={500}/></label><button className="button secondary" disabled={busy}>Save decision</button></form></details>
}

