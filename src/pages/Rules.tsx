import { useState } from 'react'
import { Download, Plus, Save, Trash2, Upload } from 'lucide-react'
import { categories, checklistSchema, invoiceKeys, itemKeys, labels, operators, productKeys, severity, type Checklist, type Rule } from '../../shared/schemas/domain'
import { PageHeader, Panel } from '../components/ui'
import { createRule } from '../features/checklists'
import { errorMessage, useWorkspace } from '../hooks/workspace'
import { downloadJSON } from '../services/download'
import { saveChecklist } from '../storage/repository'

const keys = [...new Set([...productKeys, ...invoiceKeys, ...itemKeys])]
const hints: Record<Rule['operator'], string> = {
  present: 'Requires a readable field.', exact: 'Exact match to the expected value.', 'ignore-case': 'Ignores capitalization and whitespace.',
  range: 'Expected is the lower bound and secondary is the upper bound.', date: 'Requires a valid ISO date (YYYY-MM-DD).',
  'date-order': 'Expected is the other field key. This date must be on or after that field.',
  'min-length': 'Expected is the minimum number of characters.', language: 'Use en for Latin text or ar for Arabic script.',
  pattern: 'Use a bounded expression, e.g. ^[A-Z]{2}[0-9]{3}$. Groups and unbounded repeats are disabled.',
  allowed: 'Separate acceptable values with |.', compare: 'Expected is the invoice field key to compare.',
  conditional: 'Requires this field when the secondary field key matches expected.',
}

export default function Rules() {
  const { checklists, refresh, notify } = useWorkspace()
  const [draft, setDraft] = useState<Checklist>(() => checklists[0] ?? { id: crypto.randomUUID(), name: 'New checklist',
    rules: [createRule(categories[0], 'productName', 'present', '', false)] })
  const [busy, setBusy] = useState(false)
  function update(index: number, data: Partial<Rule>) { setDraft({ ...draft, rules: draft.rules.map((rule, position) => position === index ? { ...rule, ...data } : rule) }) }
  return <>
    <PageHeader title="Compliance rules" description="Create and reuse deterministic checklists with documented sources and evidence requirements.">
      <button className="button primary" onClick={() => setDraft({ id: crypto.randomUUID(), name: 'New checklist', rules: [createRule(categories[0], 'productName', 'present', '', false)] })}><Plus size={17}/> New checklist</button>
    </PageHeader>
    <div className="callout warning">Illustrative templates demonstrate validation logic. Verify the source, effective date, and applicability before using a rule for formal compliance.</div>
    <div className="rules-layout">
      <Panel title="Checklists"><ul className="checklist-picker">{checklists.map(item => <li key={item.id}>
        <button className={draft.id === item.id ? 'selected' : ''} onClick={() => setDraft(item)}><strong>{item.name}</strong><small>{item.rules.length} rules</small></button>
      </li>)}</ul></Panel>
      <Panel title="Checklist editor" actions={<button className="button secondary" onClick={() => downloadJSON('checklist-' + draft.id + '.json', draft)}><Download size={17}/> Export JSON</button>}>
        <form className="form-body" onSubmit={async event => {
          event.preventDefault()
          setBusy(true)
          try {
            const checked = checklistSchema.parse(draft)
            const value = checked.id.startsWith('template-') ? { ...checked, id: crypto.randomUUID(), name: checked.name + ' · Copy' } : checked
            await saveChecklist(value); await refresh(); setDraft(value); notify('Checklist saved.')
          } catch (error) { notify(errorMessage(error), true) } finally { setBusy(false) }
        }}>
          <label>Checklist name<input value={draft.name} onChange={event => setDraft({ ...draft, name: event.target.value })} required maxLength={440}/></label>
          <div className="rules-editor">
            {draft.rules.map((rule, index) => <details key={rule.id}><summary><strong>{rule.name || 'New rule'}</strong><span className="quiet-chip">{rule.severity} · {rule.operator}</span></summary>
              <div className="form-body nested-form">
                <div className="form-grid">
                  <label>Rule name<input value={rule.name} onChange={event => update(index, { name: event.target.value })} required maxLength={500}/></label>
                  <label>Product category<select value={rule.category} onChange={event => update(index, { category: event.target.value as Rule['category'] })}>{categories.map(value => <option key={value}>{value}</option>)}</select></label>
                  <label>Required field<select value={rule.field} onChange={event => update(index, { field: event.target.value })}>
                    {!keys.some(key => key === rule.field) && <option value={rule.field}>{rule.field}</option>}
                    {keys.map(key => <option value={key} key={key}>{labels[key]}</option>)}</select></label>
                  <label>Operator<select value={rule.operator} onChange={event => update(index, { operator: event.target.value as Rule['operator'] })}>{operators.map(value => <option key={value}>{value}</option>)}</select></label>
                  {['compare', 'date-order'].includes(rule.operator) ? <label>Expected field<select value={rule.expected} onChange={event => update(index, { expected: event.target.value })}><option value="">Select field</option>{keys.map(key => <option value={key} key={key}>{labels[key]}</option>)}</select></label>
                    : <label>Expected value<input value={rule.expected} onChange={event => update(index, { expected: event.target.value })} maxLength={500}/></label>}
                  {rule.operator === 'conditional' ? <label>Condition field<select value={rule.secondary} onChange={event => update(index, { secondary: event.target.value })}><option value="">Select field</option>{keys.map(key => <option value={key} key={key}>{labels[key]}</option>)}</select></label>
                    : rule.operator === 'range' ? <label>Upper bound<input value={rule.secondary} onChange={event => update(index, { secondary: event.target.value })} maxLength={500}/></label> : null}
                  <label>Severity<select value={rule.severity} onChange={event => update(index, { severity: event.target.value as Rule['severity'] })}>{severity.options.map(value => <option key={value}>{value}</option>)}</select></label>
                  <label>Requirement source<input value={rule.source} onChange={event => update(index, { source: event.target.value })} required maxLength={500}/></label>
                  <label>Requirement version<input value={rule.version} onChange={event => update(index, { version: event.target.value })} required maxLength={500}/></label>
                  <label>Jurisdiction<input value={rule.jurisdiction} onChange={event => update(index, { jurisdiction: event.target.value })} maxLength={500}/></label>
                  <label>Effective date<input type="date" value={rule.effectiveDate} onChange={event => update(index, { effectiveDate: event.target.value })}/></label>
                  <label>Evidence requirement<input value={rule.evidence} onChange={event => update(index, { evidence: event.target.value })} maxLength={500}/></label>
                  <label>Description<input value={rule.description} onChange={event => update(index, { description: event.target.value })} maxLength={500}/></label>
                  <label className="checkbox"><input type="checkbox" checked={rule.illustrative} onChange={event => update(index, { illustrative: event.target.checked })}/> Illustrative rule</label>
                </div>
                <p className="muted">{hints[rule.operator]}</p>
                <button className="button danger" type="button" disabled={draft.rules.length === 1} onClick={() => setDraft({ ...draft, rules: draft.rules.filter((_, position) => position !== index) })}><Trash2 size={16}/> Remove rule</button>
              </div>
            </details>)}
          </div>
          <div className="actions wrap">
            <button className="button secondary" type="button" disabled={draft.rules.length >= 150} onClick={() => setDraft({ ...draft, rules: [...draft.rules, createRule(draft.rules.at(-1)?.category ?? categories[0], 'productName', 'present', '', false)] })}><Plus size={17}/> Add rule</button>
            <button className="button primary" disabled={busy}><Save size={17}/> Save checklist</button>
          </div>
        </form>
      </Panel>
    </div>
    <Panel title="Import checklist" description="Load a validated InspectFlow checklist JSON file into the editor.">
      <div className="form-body"><label><span className="inline-icon"><Upload size={16}/> Checklist JSON</span><input type="file" accept=".json,application/json" onChange={async event => {
        const file = event.target.files?.[0]
        if (!file) return
        event.target.value = ''
        try { if (file.size > 2_000_000) throw new Error('Checklist file is too large.'); setDraft(checklistSchema.parse(JSON.parse(await file.text()))); notify('Checklist loaded. Save to add it to the workspace.') }
        catch (error) { notify(errorMessage(error), true) }
      }}/></label></div>
    </Panel>
  </>
}

