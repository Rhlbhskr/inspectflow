import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Archive, Download, FileSpreadsheet, FileText } from 'lucide-react'
import { type Inspection } from '../../shared/schemas/domain'
import { approved } from '../features/metrics'
import { errorMessage, useWorkspace } from '../hooks/workspace'
import { getReports, savedReport } from '../storage/repository'
import { download } from '../services/download'

export function ReportActions({ record }: { record: Inspection }) {
  const [busy, setBusy] = useState('')
  const { notify } = useWorkspace()
  const saved = useQuery({ queryKey: ['reports', record.id, record.updatedAt], queryFn: () => getReports(record.id) })
  return <div className="form-body">
    <div className="callout">{approved(record) ? 'Approved report' : 'Draft report'} · {record.synthetic ? 'Synthetic demonstration' : 'Local reviewer identity'}
      <p>The PDF uses ASCII text. Word, Excel, and JSON preserve the original multilingual fields.</p>
    </div>
    <div className="actions wrap">{(['pdf', 'docx', 'xlsx', 'zip'] as const).map(format => <button key={format} className={'button ' + (format === 'zip' ? 'primary' : 'secondary')} disabled={!!busy} onClick={async () => {
      setBusy(format)
      try {
        const { generate } = await import('../services/reports')
        await generate(record, format)
        await saved.refetch()
        notify('Generated ' + format.toUpperCase() + ' for ' + record.reference + '.')
      }
      catch (error) { notify(errorMessage(error), true) }
      finally { setBusy('') }
    }}>{format === 'zip' ? <Archive size={17}/> : format === 'xlsx' ? <FileSpreadsheet size={17}/> : <FileText size={17}/>}
      {busy === format ? 'Generating…' : { pdf: 'PDF report', docx: 'Word report', xlsx: 'Excel workbook', zip: 'Download package' }[format]}</button>)}</div>
    {!!saved.data?.length && <ul className="rule-preview">{saved.data.map(report => <li key={report.format}>
      <div><strong>{report.filename}</strong><small className="cell-note">{new Date(report.generatedAt).toLocaleString()}{report.revision !== record.updatedAt ? ' · Earlier revision' : ''}</small></div>
      <button className="button secondary" onClick={async () => {
        try { download(report.filename, await savedReport(report)) } catch (error) { notify(errorMessage(error), true) }
      }}><Download size={16}/> Download saved {report.format.toUpperCase()}</button>
    </li>)}</ul>}
  </div>
}

