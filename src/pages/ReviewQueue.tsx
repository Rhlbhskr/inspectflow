import { Badge, Empty, PageHeader, Panel, shortDate } from '../components/ui'
import { useWorkspace } from '../hooks/workspace'
import { Link } from 'react-router-dom'
import { useState } from 'react'

export default function ReviewQueue() {
  const { records } = useWorkspace()
  const [status, setStatus] = useState('')
  const queue = records.filter(record => ['Awaiting Review', 'Corrections Required'].includes(record.status))
  const shown = queue.filter(record => !status || status === record.status)
  return <>
    <PageHeader title="Review queue" description="Open inspections awaiting evidence verification, a reviewer decision, or corrections."/>
    <Panel title="Assigned inspections" description={shown.length + ' inspections'} actions={
      <select aria-label="Review status" value={status} onChange={event => setStatus(event.target.value)}>
        <option value="">All review states</option><option>Awaiting Review</option><option>Corrections Required</option>
      </select>}>
      {shown.length ? <div className="table-scroll"><table><thead><tr><th>Inspection</th><th>Client</th><th>Reviewer</th><th>Inspection date</th><th>Open findings</th><th>Status</th></tr></thead>
        <tbody>{shown.map(record => <tr key={record.id}>
          <td><Link className="row-link" to={'/inspections/' + record.id + '?tab=review'}>{record.reference}</Link>{record.synthetic && <small className="cell-note">Synthetic</small>}</td>
          <td>{record.client}</td><td>{record.reviewer || 'Unassigned'}</td><td>{shortDate(record.date)}</td>
          <td>{record.findings.filter(finding => finding.decision !== 'Accepted' && !finding.override).length}</td><td><Badge value={record.status}/></td>
        </tr>)}</tbody></table></div> : <Empty title="Review queue is empty" description="Processed inspections appear here when they are ready for review."/>}
    </Panel>
  </>
}

