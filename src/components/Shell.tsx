import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import { Activity, BarChart3, ChevronDown, ChevronsUpDown, ClipboardList, FileChartColumn, FileScan, FlaskConical, Image, LayoutGrid, Menu, Moon, PanelLeftClose, Plus, Settings, ShieldCheck, Sun, Workflow } from 'lucide-react'
import { useWorkspace } from '../hooks/workspace'
import { getSetting, setSetting } from '../storage/repository'

const links = [
  ['Overview', '/', LayoutGrid], ['New Inspection', '/new', Plus], ['Inspections', '/inspections', ClipboardList],
  ['Invoice Intelligence', '/invoices', FileScan], ['Product Inspector', '/products', Image], ['Compliance Rules', '/rules', ShieldCheck],
  ['Review Queue', '/review', ClipboardList],
  ['Reports', '/reports', FileChartColumn], ['Automation', '/automation', Workflow], ['Analytics', '/analytics', BarChart3],
  ['Settings', '/settings', Settings],
] as const

export default function Shell() {
  const [compact, setCompact] = useState(false)
  const [mobile, setMobile] = useState(false)
  const [dark, setDark] = useState(false)
  const { records, invalid } = useWorkspace()
  const location = useLocation()
  useEffect(() => { void getSetting('theme').then(value => setDark(value === 'dark')).catch(() => undefined) }, [])
  useEffect(() => { document.documentElement.dataset.theme = dark ? 'dark' : 'light' }, [dark])
  const current = links.find(link => link[1] === location.pathname)?.[0] ?? 'Inspection details'
  return <div className={'shell ' + (compact ? 'compact ' : '') + (mobile ? 'mobile-open' : '')}>
    <a className="skip" href="#main">Skip to content</a>
    <aside className="sidebar" id="navigation">
      <div className="brand"><div className="brand-icon"><Activity size={22}/></div><div><strong>InspectFlow</strong><small>Quality operations</small></div></div>
      <NavLink to="/settings" className="workspace-picker" onClick={() => setMobile(false)}>
        <span className="workspace-symbol">IW</span><span><strong>Inspection workspace</strong><small>Local SQLite workspace</small></span><ChevronsUpDown size={14}/>
      </NavLink>
      <nav aria-label="Main navigation">
        {links.map(([label, path, Icon], index) => <div key={path}>
          {[0, 3, 6].includes(index) && <p className="nav-caption">{index === 0 ? 'WORKSPACE' : index === 3 ? 'QUALITY TOOLS' : 'OPERATIONS'}</p>}
          <NavLink to={path} end={path === '/'} title={label} onClick={() => setMobile(false)}><Icon size={18}/><span>{label}</span></NavLink>
        </div>)}
      </nav>
      <div className="sidebar-footer">
        <button className="sidebar-toggle" onClick={() => { setCompact(!compact); setMobile(false) }} aria-label={compact ? 'Expand navigation' : 'Collapse navigation'}>
          <PanelLeftClose size={18}/><span>{compact ? 'Expand' : 'Collapse sidebar'}</span>
        </button>
      </div>
    </aside>
    {mobile && <button className="nav-scrim" aria-label="Close navigation" onClick={() => setMobile(false)} />}
    <div className="main-column">
      <header className="topbar"><div className="breadcrumb">
        <button className="icon-button mobile-menu" aria-label="Open navigation" aria-expanded={mobile} aria-controls="navigation" onClick={() => setMobile(!mobile)}><Menu size={21}/></button>
        <span>Workspace</span><ChevronDown size={14} className="breadcrumb-divider"/><strong>{current}</strong>
      </div>
      <div className="top-actions">
        {records.some(row => row.synthetic) && <span className="demo-chip"><FlaskConical size={14}/> Demo data</span>}
        <button className="icon-button" aria-label={dark ? 'Switch to light mode' : 'Switch to dark mode'} onClick={() => {
          setDark(!dark); void setSetting('theme', dark ? 'light' : 'dark').catch(() => undefined)
        }}>{dark ? <Sun size={19}/> : <Moon size={19}/>}</button>
        <NavLink to="/settings" className="avatar" aria-label="Local reviewer settings">LR</NavLink>
      </div></header>
      <main id="main" tabIndex={-1}>
        {invalid > 0 && <div className="callout warning" role="status">{invalid} invalid local record(s) were skipped.</div>}
        <Outlet/>
      </main>
    </div>
  </div>
}

