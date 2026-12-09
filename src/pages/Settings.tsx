import { useEffect, useState } from 'react'
import { Database, Download, FlaskConical, Trash2, Upload } from 'lucide-react'
import { PageHeader, Panel } from '../components/ui'
import { seedDemo } from '../features/demo'
import { errorMessage, useWorkspace } from '../hooks/workspace'
import { downloadJSON } from '../services/download'
import { clearWorkspace, exportWorkspace, restoreWorkspace } from '../storage/repository'
import { request } from '../services/api'
import { z } from 'zod'

export default function Settings() {
  const { records, refresh, notify } = useWorkspace()
  const [storage, setStorage] = useState<{ databaseBytes: number; assetBytes: number }>()
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    void request('/workspace/storage').then(response => response.json())
      .then(value => setStorage(z.object({ databaseBytes: z.number(), assetBytes: z.number() }).parse(value))).catch(() => undefined)
  }, [records])
  async function work(run: () => Promise<void>) {
    setBusy(true)
    try { await run(); await refresh() }
    catch (error) { notify(errorMessage(error), true) }
    finally { setBusy(false) }
  }
  const mb = (value: number | undefined) => value === undefined ? 'Unavailable' : (value / 1024 / 1024).toFixed(2) + ' MiB'
  return <>
    <PageHeader title="Settings" description="Manage the local workspace, backups, and demonstration data."/>
    <Panel title="Local storage" description="Inspection records use SQLite. Uploaded evidence and generated reports use local files.">
      <dl className="fact-list">
        <div><dt><Database size={17}/> Inspections</dt><dd>{records.length}</dd></div>
        <div><dt>Documents in inspection records</dt><dd>{mb(records.reduce((sum, row) => sum + row.documents.reduce((total, doc) => total + doc.size, 0), 0))}</dd></div>
        <div><dt>SQLite database</dt><dd>{mb(storage?.databaseBytes)}</dd></div>
        <div><dt>Managed files on disk</dt><dd>{mb(storage?.assetBytes)}</dd></div>
      </dl>
      <div className="form-body"><p className="callout">Data remains on the machine running FastAPI. Use a backup to move the workspace across devices.</p></div>
    </Panel>
    <Panel title="Backup and restore" description="Backups include original documents and may contain sensitive inspection data.">
      <div className="form-body">
        <button className="button primary" disabled={busy} onClick={() => void work(async () => {
          downloadJSON('inspectflow-workspace.json', await exportWorkspace()); notify('Workspace backup generated.')
        })}><Download size={17}/> Download backup</button>
        <label><span className="inline-icon"><Upload size={17}/> Restore and replace workspace</span><input type="file" accept=".json,application/json" disabled={busy} onChange={event => {
          const file = event.target.files?.[0]
          event.target.value = ''
          if (!file || !window.confirm('Replace this workspace with the selected backup?')) return
          void work(async () => {
            if (file.size > 200 * 1024 * 1024) throw new Error('Backups over 200 MiB cannot be restored in the browser.')
            await restoreWorkspace(JSON.parse(await file.text())); notify('Workspace restored.')
          })
        }}/></label>
      </div>
    </Panel>
    <Panel title="Demonstration and data removal"><div className="form-body actions wrap">
      <button className="button secondary" disabled={busy} onClick={() => void work(async () => {
        const count = await seedDemo(); notify(count + ' synthetic inspections added.')
      })}><FlaskConical size={17}/> Load synthetic demo</button>
      <button className="button danger" disabled={busy} onClick={() => {
        if (window.confirm('Permanently clear inspections, files, custom rules, and settings in the local workspace?')) void work(async () => {
          await clearWorkspace(); notify('Local workspace cleared.')
        })
      }}><Trash2 size={17}/> Clear local workspace</button>
    </div></Panel>
  </>
}

