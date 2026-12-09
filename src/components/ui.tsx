import type { ReactNode } from 'react'
import { CircleCheck, ClipboardCheck, FileText, SearchX, ShieldCheck } from 'lucide-react'

export function PageHeader({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return <div className="page-heading"><div><h1>{title}</h1><p>{description}</p></div>{children && <div className="actions">{children}</div>}</div>
}
export function Badge({ value }: { value: string }) {
  const tone = ['Approved', 'Pass', 'Accepted', 'Connected'].includes(value) ? 'green' :
    ['Corrections Required', 'Fail', 'Rejected', 'Unreadable'].includes(value) ? 'red' :
    ['Awaiting Review', 'Requires Review', 'Missing', 'Pending'].includes(value) ? 'amber' :
    ['Processing', 'Documents Uploaded'].includes(value) ? 'blue' : 'neutral'
  return <span className={'badge ' + tone}><span aria-hidden="true" />{value}</span>
}
export function Empty({ title, description, children }: { title: string; description: string; children?: ReactNode }) {
  return <div className="empty"><SearchX size={25}/><strong>{title}</strong><p>{description}</p>{children}</div>
}
export function Panel({ title, description, actions, children, className = '' }: {
  title: string; description?: string; actions?: ReactNode; children: ReactNode; className?: string;
}) {
  return <section className={'panel ' + className}><div className="panel-heading">
    <div><h2>{title}</h2>{description && <p>{description}</p>}</div>{actions && <div className="actions">{actions}</div>}
  </div>{children}</section>
}
export const shortDate = (value: string) => new Date(value.length === 10 ? value + 'T00:00:00' : value).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })
export function MetricCards({ total, waiting, completed, failed, docs }: { total: number; waiting: number; completed: number; failed: number; docs: number }) {
  const cards = [
    { label: 'Total inspections', value: total, icon: ClipboardCheck, tone: 'teal', caption: 'In this workspace' },
    { label: 'Awaiting review', value: waiting, icon: ShieldCheck, tone: 'amber', caption: 'Ready for reviewer action' },
    { label: 'Completed', value: completed, icon: CircleCheck, tone: 'green', caption: 'Approved inspections' },
    { label: 'Documents processed', value: docs, icon: FileText, tone: 'blue', caption: failed + ' failed checklist items' },
  ]
  return <div className="metric-grid">
    {cards.map(({ label, value, icon: Icon, tone, caption }) => <section className="metric-card" key={label}>
      <div className="metric-top"><div className={'metric-icon ' + tone}><Icon size={20}/></div><span>{label}</span></div>
      <strong>{value}</strong><small>{caption}</small>
    </section>)}
  </div>
}

