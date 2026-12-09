import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { ChevronRight, Plus, Search } from 'lucide-react'
import { categories, statuses, type Inspection } from '../../shared/schemas/domain'
import { Badge, Empty, PageHeader, Panel, shortDate } from '../components/ui'
import { newInspection } from '../features/engine'
import { errorMessage, useWorkspace } from '../hooks/workspace'
import { repository } from '../storage/repository'

export default function Inspections() {
  const { records } = useWorkspace()
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [category, setCategory] = useState('')
  const [scope, setScope] = useState('')
  const shown = records.filter(row => (!status || row.status === status) && (!category || row.category === category) &&
    (!scope || row.synthetic === (scope === 'demo')) && [row.reference, row.client, row.supplier, row.reviewer].some(value => value.toLowerCase().includes(query.trim().toLowerCase())))
  return <>
    <PageHeader title="Inspections" description="Find, review, and manage inspections across the workspace."><Link className="button primary" to="/new"><Plus size={18}/> New inspection</Link></PageHeader>
    <Panel title="Inspection register" description={shown.length + ' of ' + records.length + ' inspections'}>
      <div className="filters">
        <label className="search-field"><Search size={17}/><input aria-label="Search inspections" placeholder="Search reference, client, or supplier" value={query} onChange={event => setQuery(event.target.value)}/></label>
        <select aria-label="Filter by status" value={status} onChange={event => setStatus(event.target.value)}><option value="">All statuses</option>{statuses.map(value => <option key={value}>{value}</option>)}</select>
        <select aria-label="Filter by category" value={category} onChange={event => setCategory(event.target.value)}><option value="">All categories</option>{categories.map(value => <option key={value}>{value}</option>)}</select>
        <select aria-label="Filter by source" value={scope} onChange={event => setScope(event.target.value)}><option value="">All records</option><option value="demo">Synthetic demo</option><option value="workspace">Workspace records</option></select>
      </div>
      {shown.length ? <div className="table-scroll"><table><thead><tr><th>Reference</th><th>Client and supplier</th><th>Category</th><th>Inspection date</th><th>Reviewer</th><th>Status</th><th><span className="sr-only">Open</span></th></tr></thead>
        <tbody>{shown.map(row => <tr key={row.id}>
          <td><Link className="row-link" to={'/inspections/' + row.id}>{row.reference}</Link>{row.synthetic && <small className="cell-note">Synthetic</small>}</td>
          <td><strong>{row.client}</strong><small className="cell-note">{row.supplier}</small></td><td>{row.category}</td><td>{shortDate(row.date)}</td><td>{row.reviewer || 'Unassigned'}</td><td><Badge value={row.status}/></td>
          <td><Link className="icon-button" aria-label={'Open ' + row.reference} to={'/inspections/' + row.id}><ChevronRight size={17}/></Link></td>
        </tr>)}</tbody></table></div> : <Empty title="No inspections found" description="Change the filters or create a new inspection."/>}
    </Panel>
  </>
}

export function InspectionForm({ record, submit, action, busy }: { record?: Inspection; submit: (values: Pick<Inspection, 'client' | 'supplier' | 'category' | 'date' | 'reviewer'>, checklistId: string) => Promise<void>; action: string; busy: boolean }) {
  const { checklists } = useWorkspace()
  const [category, setCategory] = useState<Inspection['category']>(record?.category ?? categories[0])
  const applicable = checklists.filter(item => item.rules.some(rule => rule.category === category))
  const [selected, setSelected] = useState(record?.checklistId ?? applicable[0]?.id)
  const checklistId = applicable.some(item => item.id === selected) ? selected : applicable[0]?.id
  async function handle(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    if (!checklistId) return
    await submit({ client: String(values.get('client')).trim(), supplier: String(values.get('supplier')).trim(),
      date: String(values.get('date')), reviewer: String(values.get('reviewer')).trim(), category }, checklistId)
  }
  return <form className="form-body" onSubmit={event => void handle(event)}>
    <div className="form-grid">
      <label>Client name<input name="client" maxLength={120} defaultValue={record?.client} required placeholder="e.g. Northshore Retail"/></label>
      <label>Supplier name<input name="supplier" maxLength={120} defaultValue={record?.supplier} required placeholder="e.g. Meridian Works"/></label>
      <label>Product category<select value={category} onChange={event => setCategory(event.target.value as Inspection['category'])}>{categories.map(value => <option key={value}>{value}</option>)}</select></label>
      <label>Inspection date<input type="date" name="date" defaultValue={record?.date ?? new Date().toLocaleDateString('sv-SE')} required/></label>
      <label>Assigned reviewer<input name="reviewer" maxLength={120} defaultValue={record?.reviewer} placeholder="Local reviewer name"/></label>
      <label>Checklist<select value={checklistId} onChange={event => setSelected(event.target.value)}>{applicable.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
    </div>
    <p className="muted">Review actions use the assigned name. Reviewer identity is self-reported in this browser workspace.</p>
    <button className="button primary" disabled={busy || !checklistId}>{busy ? 'Saving…' : action}</button>
  </form>
}

export const steps = ['Details', 'Invoices', 'Artwork', 'Checklist', 'Extract', 'Validate', 'Review', 'Approval', 'Package'] as const
export const stepTabs = ['details', 'invoices', 'artwork', 'checklist', 'extract', 'validate', 'review', 'approval', 'package'] as const
export type StepTab = typeof stepTabs[number]

export function Stepper({ record, active }: { record?: Inspection; active: StepTab }) {
  return <ol className="stepper" aria-label="Inspection steps">{steps.map((step, index) => {
    const current = stepTabs[index] === active
    const inside = <><span>{index + 1}</span><strong>{step}</strong></>
    return <li key={step} className={current ? 'current' : ''}>{record
      ? <Link to={'/inspections/' + record.id + '?tab=' + stepTabs[index]} aria-current={current ? 'step' : undefined}>{inside}</Link>
      : <div aria-current={current ? 'step' : undefined}>{inside}</div>}</li>
  })}</ol>
}

export function NewInspection() {
  const { checklists, refresh, notify } = useWorkspace()
  const navigate = useNavigate()
  const [busy, setBusy] = useState(false)
  return <>
    <PageHeader title="New inspection" description="Enter the inspection details to begin the guided workflow."/>
    <Stepper active="details"/>
    <Panel title="Inspection details" description="Record the parties, product category, and assignment.">
      <InspectionForm busy={busy} action="Create and add invoices" submit={async (values, checklistId) => {
        setBusy(true)
        try {
          if (!values.client || !values.supplier) throw new Error('Client and supplier are required.')
          const checklist = checklists.find(item => item.id === checklistId)
          if (!checklist) throw new Error('Select a checklist.')
          const record = newInspection(values, checklist)
          await repository.save(record)
          await refresh()
          navigate('/inspections/' + record.id + '?tab=invoices')
        } catch (error) { notify(errorMessage(error), true) }
        finally { setBusy(false) }
      }}/>
    </Panel>
  </>
}

