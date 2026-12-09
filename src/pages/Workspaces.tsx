import { Link } from 'react-router-dom'
import { FileScan, Image, Plus } from 'lucide-react'
import { Badge, Empty, PageHeader, Panel } from '../components/ui'
import { ReportActions } from '../components/ReportActions'
import { useWorkspace } from '../hooks/workspace'
import { useState } from 'react'

export function DocumentWorkspace({ product = false }: { product?: boolean }) {
  const { records } = useWorkspace()
  const rows = records.flatMap(record => record.documents.filter(doc => product ? ['Product', 'Artwork'].includes(doc.kind) : doc.kind === 'Invoice').map(doc => ({ record, doc })))
  const Icon = product ? Image : FileScan
  return <>
    <PageHeader title={product ? 'Product inspector' : 'Invoice intelligence'} description={product
      ? 'Inspect product packaging and multilingual labels alongside source evidence.'
      : 'Extract structured invoice fields, reconcile line items, and inspect financial checks.'}>
      <Link className="button primary" to="/new"><Plus size={17}/> New inspection</Link>
    </PageHeader>
    <Panel title={product ? 'Product evidence library' : 'Commercial invoice library'} description={rows.length + ' documents in this workspace'}>
      {rows.length ? <div className="table-scroll"><table><thead><tr><th>Source document</th><th>Inspection</th><th>Client</th><th>Extraction</th><th>Actions</th></tr></thead>
        <tbody>{rows.map(({ record, doc }) => <tr key={doc.id}><td><span className="inline-icon"><Icon size={17}/><strong>{doc.name}</strong></span><small className="cell-note">{doc.kind}{record.synthetic ? ' · Synthetic demo' : ''}</small></td>
          <td><Link className="row-link" to={'/inspections/' + record.id}>{record.reference}</Link></td><td>{record.client}</td>
          <td><Badge value={doc.extractions.at(-1)?.error ? 'Fail' : doc.extractions.at(-1)?.method ?? 'Pending'}/></td>
          <td><div className="actions wrap"><Link className="button secondary" to={'/inspections/' + record.id + '?tab=' + (product ? 'artwork' : 'invoices') + '&doc=' + doc.id}>View sources</Link>
            <Link className="text-link" to={'/inspections/' + record.id + '?tab=review&doc=' + doc.id}>Review</Link></div></td>
        </tr>)}</tbody></table></div> : <Empty title="No source documents yet" description="Add files to an inspection to see them here."/>}
    </Panel>
  </>
}
export function Reports() {
  const { records } = useWorkspace()
  const [selected, setSelected] = useState('')
  const record = records.find(row => row.id === selected) ?? records[0]
  return <>
    <PageHeader title="Reports" description="Generate and download inspection documentation, spreadsheets, and evidence packages."/>
    <Panel title="Generate report">
      {record ? <>
        <div className="form-body"><label>Inspection<select value={record.id} onChange={event => setSelected(event.target.value)}>{records.map(row => <option value={row.id} key={row.id}>{row.reference} · {row.client} · {row.status}</option>)}</select></label></div>
        <ReportActions key={record.id} record={record}/>
      </> : <Empty title="No available inspections" description="Create an inspection before generating reports."/>}
    </Panel>
  </>
}

