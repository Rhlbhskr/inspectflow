import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Archive, FileOutput, FolderInput, Workflow } from 'lucide-react'
import { z } from 'zod'
import { Badge, Empty, PageHeader, Panel } from '../components/ui'
import { errorMessage, useWorkspace } from '../hooks/workspace'
import { jsonBody, request } from '../services/api'

const workflow = [
  { title: 'Document intake', action: 'intake', icon: FolderInput, description: 'Process ready manifests from the inbox and organize the source documents by inspection reference.' },
  { title: 'Report preparation', action: 'prepare', icon: FileOutput, description: 'Generate evidence packages and place drafts in the review folder.' },
  { title: 'Approval and archive', action: 'archive', icon: Archive, description: 'Apply reviewer decision files or route completed reviews to the archive or corrections folder.' },
] as const

export default function Automation() {
  const { notify, refresh } = useWorkspace()
  const [working, setWorking] = useState('')
  const [output, setOutput] = useState('')
  const config = useQuery({ queryKey: ['api-status'], queryFn: async () => {
    return z.object({ ready: z.boolean(), liveAI: z.boolean(), ocrEngine: z.string() }).parse(await (await request('/status')).json())
  }, retry: false })
  const history = useQuery({ queryKey: ['automation-events'], queryFn: async () => {
    return z.array(z.object({ id: z.string(), action: z.string(), at: z.string(), result: z.string(), reference: z.string().optional() }))
      .parse(await (await request('/automation/events')).json())
  } })
  async function run(action: string) {
    setWorking(action)
    try {
      const response = await request('/automation/run', { ...jsonBody('POST', { action }), signal: AbortSignal.timeout(260_000) })
      const result = await response.json()
      setOutput(JSON.stringify(result, null, 2))
      await Promise.all([history.refetch(), refresh()])
      notify(result.failures?.length ? 'Automation finished with items to review.' : 'Local workflow completed.', !!result.failures?.length)
    } catch (error) { notify(errorMessage(error), true) }
    finally { setWorking('') }
  }
  return <>
    <PageHeader title="Automation" description="Run local folder workflows directly or invoke the same steps from Power Automate Desktop.">
      <button className="button primary" disabled={!!working} onClick={() => void run('run')}><Workflow size={18}/>{working === 'run' ? 'Running…' : 'Run all workflows'}</button>
    </PageHeader>
    <div className="callout">Workspace automation folder · <code>workspace-data/automation</code> by default<br/>
      Backend {config.data?.ready ? 'ready' : 'unavailable'} · OCR {config.data?.ocrEngine ?? 'unavailable'} · Gemini {config.data?.liveAI ? 'enabled' : 'disabled'}</div>
    <div className="triple-grid">{workflow.map(({ title, action, icon: Icon, description }) =>
      <Panel key={action} title={title}><div className="form-body"><Icon size={22}/><p>{description}</p>
        <button className="button secondary" disabled={!!working} onClick={() => void run(action)}>{working === action ? 'Running…' : 'Run ' + title.toLowerCase()}</button>
      </div></Panel>)}</div>
    <Panel title="Latest workflow result" description="The runner also writes workflow-result.json and tracker.xlsx to the automation folder.">
      {output ? <div className="form-body"><pre role="status">{output}</pre></div> : <Empty title="Ready for local files" description="Add an intake manifest and source documents, then run intake."/>}
    </Panel>
    <Panel title="Processing history" description="Saved outcomes from the shared command-line and browser runner.">
      {history.data?.length ? <div className="table-scroll"><table><thead><tr><th>Action</th><th>Reference</th><th>Timestamp</th><th>Outcome</th></tr></thead>
        <tbody>{history.data.map(event => <tr key={event.id}><td>{event.action}</td><td>{event.reference ?? '—'}</td>
          <td>{new Date(event.at).toLocaleString()}</td><td><Badge value={event.result}/></td></tr>)}</tbody></table></div>
        : <Empty title="No workflow events" description="Run a workflow to populate this history."/>}
    </Panel>
  </>
}

