import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { z } from 'zod'
import { Download } from 'lucide-react'
import { categories, kinds, severity, statuses } from '../../shared/schemas/domain'
import { MetricCards, PageHeader, Panel } from '../components/ui'
import { emptyFilters, filterRecords, metricRows, metrics, type Filters } from '../features/metrics'
import { errorMessage, useWorkspace } from '../hooks/workspace'
import { download, downloadCSV } from '../services/download'
import { request } from '../services/api'
import { Bars, Breakdown, Series } from './Dashboard'

export default function Analytics() {
  const { records, notify } = useWorkspace()
  const [filters, setFilters] = useState<Filters>(emptyFilters)
  const [scope, setScope] = useState('all')
  const data = filterRecords(records.filter(row => scope === 'all' || row.synthetic === (scope === 'demo')), filters)
  const query = new URLSearchParams({ start: filters.from, end: filters.to, category: filters.category, status: filters.status,
    supplier: filters.supplier, severity: filters.severity, kind: filters.kind, scope }).toString()
  const tracked = useQuery({ queryKey: ['analytics', query], queryFn: async () => {
    const response = await request('/analytics?' + query)
    return z.object({ metrics: z.array(z.tuple([z.string(), z.number().nullable()])) }).parse(await response.json()).metrics
  } })
  const local = metricRows(data, filters)
  const labels = new Set(tracked.data?.map(row => row[0]))
  const rows = tracked.data ? [...tracked.data, ...local.filter(row => !labels.has(String(row[0])))] : local
  const counts = metrics(data, filters)
  const set = (key: keyof Filters, value: string) => setFilters({ ...filters, [key]: value })
  function select(key: keyof Filters, label: string, choices: readonly string[]) {
    return <label>{label}<select value={filters[key]} onChange={event => set(key, event.target.value)}><option value="">All</option>{choices.map(value => <option key={value}>{value}</option>)}</select></label>
  }
  return <>
    <PageHeader title="Operational analytics" description="Explore workload, review frequency, discrepancies, and measured extraction performance.">
      <button className="button secondary" onClick={() => downloadCSV('inspectflow-metrics.csv', [['Metric', 'Value'], ...rows])}><Download size={17}/> CSV</button>
      <button className="button primary" onClick={async () => {
        try {
          download('inspectflow-metrics.xlsx', await (await request('/analytics/export?' + query)).blob())
        } catch (error) { notify(errorMessage(error), true) }
      }}><Download size={17}/> Excel</button>
    </PageHeader>
    <Panel title="Filters" actions={<button className="button secondary" onClick={() => { setScope('all'); setFilters(emptyFilters) }}>Reset</button>}>
      <div className="form-body form-grid analytics-filters">
        <label>Start date<input type="date" value={filters.from} onChange={event => set('from', event.target.value)}/></label>
        <label>End date<input type="date" value={filters.to} onChange={event => set('to', event.target.value)}/></label>
        {select('category', 'Product category', categories)}{select('status', 'Inspection status', statuses)}{select('severity', 'Rule severity', severity.options)}{select('kind', 'Document type', kinds)}
        <label>Supplier<input value={filters.supplier} onChange={event => set('supplier', event.target.value)}/></label>
        <label>Record source<select value={scope} onChange={event => setScope(event.target.value)}><option value="all">All records</option><option value="demo">Synthetic demo</option><option value="workspace">Workspace records</option></select></label>
      </div>
    </Panel>
    {data.some(row => row.synthetic) && <p className="callout">This view includes synthetic records. Fixture extractions are excluded from measured extraction times.</p>}
    <MetricCards {...counts}/>
    <div className="overview-chart-grid">
      <Panel title="Inspection volume"><Series rows={counts.volume} label="Inspections"/></Panel>
      <Panel title="Issue distribution"><Breakdown rows={counts.issueDistribution} total={counts.issueDistribution.reduce((sum, row) => sum + row.value, 0)} displayLabel="Issues"/></Panel>
    </div>
    <div className="overview-chart-grid">
      <Panel title="Most common discrepancies"><Bars rows={counts.discrepancies} title="Discrepancies"/></Panel>
      <Panel title="Frequently missing fields"><Bars rows={counts.missing} title="Missing fields"/></Panel>
    </div>
    <Panel title="Processing performance" description="Manual preparation time appears when a reviewer records a measured baseline.">
      <div className="table-scroll"><table><thead><tr><th>Metric</th><th>Value</th></tr></thead><tbody>{rows.map(([label, value]) =>
        <tr key={label}><td>{label}</td><td>{typeof value === 'number' ? value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : value ?? '—'}</td></tr>)}</tbody></table></div>
    </Panel>
  </>
}

