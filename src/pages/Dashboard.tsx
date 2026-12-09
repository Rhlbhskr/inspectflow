import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { ArrowUpRight, ChevronRight, Clock3, FileText, FlaskConical, Plus, ScanLine, Timer } from 'lucide-react'
import { Badge, Empty, MetricCards, PageHeader, Panel, shortDate } from '../components/ui'
import { useWorkspace } from '../hooks/workspace'
import { metrics } from '../features/metrics'

const pieColors = ['#16786f', '#55a6a0', '#d4913c', '#6080b8', '#8c76bb', '#a0aebc', '#d16964']
const chartTooltip = { background: 'var(--panel)', border: '1px solid var(--line)', borderRadius: 8, color: 'var(--text)' }

export function Series({ rows, label, measurement = false }: { rows: { name: string; value: number }[]; label: string; measurement?: boolean }) {
  return rows.length ? <div className="chart" role="img" aria-label={label + '. ' + rows.map(row => row.name + ' ' + row.value).join(', ')}>
    <ResponsiveContainer width="100%" height="100%" minWidth={1}><AreaChart data={rows} margin={{ left: -16, right: 14, top: 12, bottom: 0 }}>
      <CartesianGrid vertical={false} stroke="var(--line)" strokeDasharray="3 3"/>
      <XAxis dataKey="name" tickFormatter={value => /^\d{4}-/.test(value) ? value.slice(5).replace('-', '/') : value} axisLine={false} tickLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }}/>
      <YAxis allowDecimals={measurement} axisLine={false} tickLine={false} tick={{ fill: 'var(--muted)', fontSize: 12 }}/>
      <Tooltip contentStyle={chartTooltip} itemStyle={{ color: 'var(--text)' }} formatter={value => [value, label]}/>
      <Area type="monotone" dataKey="value" stroke="#278b80" strokeWidth={2.5} fill="#48ad9c" fillOpacity={0.15} isAnimationActive={false} dot={{ r: 3, fill: '#278b80', strokeWidth: 0 }}/>
    </AreaChart></ResponsiveContainer>
  </div> : <Empty title="No trend data" description={measurement ? 'Measured runs appear after local or Gemini extraction.' : 'Inspections appear here by inspection date.'}/>
}
export function Breakdown({ rows, total, displayLabel = 'Inspections' }: { rows: { name: string; value: number }[]; total: number; displayLabel?: string }) {
  return rows.length ? <div className="breakdown">
    <div className="donut" aria-hidden="true"><ResponsiveContainer width="100%" height="100%" minWidth={1}>
      <PieChart><Pie data={rows} dataKey="value" nameKey="name" innerRadius="67%" outerRadius="93%" paddingAngle={2} stroke="none" isAnimationActive={false}>
        {rows.map((row, index) => <Cell key={row.name} fill={pieColors[index % pieColors.length]} />)}
      </Pie><Tooltip contentStyle={chartTooltip} itemStyle={{ color: 'var(--text)' }}/></PieChart>
    </ResponsiveContainer><div className="donut-center"><strong>{total}</strong><small>{displayLabel}</small></div></div>
    <ul className="legend">{rows.map((row, index) => <li key={row.name}><span className="legend-dot" style={{ background: pieColors[index % pieColors.length] }}/><span>{row.name}</span><strong>{row.value}</strong></li>)}</ul>
  </div> : <Empty title="No records" description="Results will appear after an inspection is saved."/>
}
export function Bars({ rows, title }: { rows: { name: string; value: number }[]; title: string }) {
  const shown = rows.slice(0, 6)
  return shown.length ? <div className="chart small" role="img" aria-label={title + '. ' + shown.map(row => row.name + ' ' + row.value).join(', ')}>
    <ResponsiveContainer width="100%" height="100%" minWidth={1}>
      <BarChart data={shown} layout="vertical" margin={{ left: 8, right: 22 }}>
        <CartesianGrid horizontal={false} stroke="var(--line)"/>
        <XAxis type="number" allowDecimals={false} tick={{ fill: 'var(--muted)', fontSize: 12 }}/>
        <YAxis type="category" dataKey="name" width={123} tick={{ fill: 'var(--muted)', fontSize: 11 }} axisLine={false} tickLine={false}/>
        <Tooltip contentStyle={chartTooltip} itemStyle={{ color: 'var(--text)' }} />
        <Bar dataKey="value" name="Count" fill="#41988b" radius={[0, 4, 4, 0]} maxBarSize={20} isAnimationActive={false}/>
      </BarChart>
    </ResponsiveContainer>
  </div> : <Empty title="No findings" description="Run validation to populate this chart."/>
}

export default function Dashboard() {
  const { records } = useWorkspace()
  const [scope, setScope] = useState('all')
  const shown = records.filter(row => scope === 'all' || row.synthetic === (scope === 'demo'))
  const mixed = shown.some(row => row.synthetic)
  const m = metrics(shown)
  const tasks = shown.filter(row => row.status === 'Awaiting Review').slice(0, 4)
  const recent = shown.flatMap(row => row.audit.map(event => ({ event, row }))).sort((a, b) => b.event.at.localeCompare(a.event.at)).slice(0, 6)
  return <>
    <PageHeader title="Overview" description="Monitor inspections, review activity, and compliance findings across your workspace.">
      <Link className="button primary" to="/new"><Plus size={18}/> New inspection</Link>
    </PageHeader>
    {mixed && <div className="demo-banner"><div className="demo-icon"><FlaskConical size={19}/></div><div><strong>Synthetic demonstration data</strong><p>Explore fictional inspections, source documents, and review history.</p></div>
      <Link to="/inspections" className="text-link">Explore inspections <ChevronRight size={16}/></Link>
    </div>}
    <div className="section-line"><h2>Workspace summary</h2><label><span className="sr-only">Record scope</span><select value={scope} onChange={event => setScope(event.target.value)}><option value="all">All records</option><option value="demo">Demo records</option><option value="workspace">Workspace records</option></select></label></div>
    <MetricCards {...m}/>
    <div className="overview-chart-grid">
      <Panel title="Inspection volume" description="Inspections by scheduled date" actions={<BarChartIcon/>}><Series rows={m.volume} label="Inspections"/></Panel>
      <Panel title="Inspection status" description="Current workflow breakdown"><Breakdown rows={m.statuses} total={m.total}/></Panel>
    </div>
    <div className="overview-chart-grid">
      <Panel title="Recent inspections" description="Latest updates in the workspace" actions={<Link className="text-link" to="/inspections">View all <ChevronRight size={15}/></Link>}>
        {shown.length ? <div className="table-scroll"><table><thead><tr><th>Inspection</th><th>Client</th><th>Date</th><th>Status</th></tr></thead>
          <tbody>{shown.slice(0, 5).map(row => <tr key={row.id}><td><Link className="row-link" to={'/inspections/' + row.id}>{row.reference}</Link></td><td>{row.client}</td><td>{shortDate(row.date)}</td><td><Badge value={row.status}/></td></tr>)}</tbody>
        </table></div> : <Empty title="No inspections yet" description="Create an inspection to begin."/>}
      </Panel>
      <Panel title="Upcoming reviews" description="Inspections ready for reviewer action">
        {tasks.length ? <ul className="task-list">{tasks.map(row => <li key={row.id}><div className="task-icon"><Clock3 size={17}/></div><div><Link className="row-link" to={'/inspections/' + row.id + '?tab=review'}>{row.reference}</Link><p>{row.reviewer || 'Unassigned'} · {shortDate(row.date)}</p></div><Link className="icon-button" to={'/inspections/' + row.id + '?tab=review'} aria-label={'Review ' + row.reference}><ArrowUpRight size={16}/></Link></li>)}</ul>
          : <Empty title="No review tasks" description="Ready inspections will appear here."/>}
      </Panel>
    </div>
    <div className="triple-grid">
      <Panel title="Compliance issues"><Bars rows={m.issueDistribution} title="Compliance issues"/></Panel>
      <Panel title="Missing product information"><Bars rows={m.missing} title="Missing fields"/></Panel>
      <Panel title="Processing and review"><dl className="fact-list">
        <div><dt><Timer size={16}/> Recorded processing</dt><dd>{m.totalSeconds ? m.totalSeconds.toFixed(1) + ' s' : '—'}</dd></div>
        <div><dt><ScanLine size={16}/> Average preparation</dt><dd>{m.preparationMinutes === null ? '—' : m.preparationMinutes.toFixed(1) + ' min'}</dd></div>
        <div><dt><FileText size={16}/> Human review</dt><dd>{m.total ? Math.round(100 * m.reviews / m.total) + '%' : '—'}</dd></div>
      </dl></Panel>
    </div>
    <div className="overview-chart-grid">
      <Panel title="Processing duration" description="Average measured extraction time by inspection date"><Series rows={m.processing} label="Seconds per document" measurement/></Panel>
      <Panel title="Human review frequency" description="Inspections with recorded review actions"><Breakdown rows={m.reviewDistribution} total={m.total}/></Panel>
    </div>
    <Panel title="Recent activity" description="Recorded inspection events">
      {recent.length ? <ul className="task-list">{recent.map(({ event, row }, index) => <li key={row.id + index}><div className="task-icon"><FileText size={16}/></div><div><strong>{event.action}</strong><p>{event.actor} · {shortDate(event.at)}</p></div><Link className="row-link" to={'/inspections/' + row.id}>{row.reference}</Link></li>)}</ul>
        : <Empty title="No activity" description="Inspection events are recorded as you work."/>}
    </Panel>
  </>
}

function BarChartIcon() { return <span className="quiet-chip">By date</span> }

