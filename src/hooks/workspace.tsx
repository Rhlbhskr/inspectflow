import { createContext, useContext, useState, type ReactNode } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getChecklists, repository } from '../storage/repository'
import { seedDemo } from '../features/demo'
import type { Checklist, Inspection } from '../../shared/schemas/domain'

const context = createContext<{
  records: Inspection[]; checklists: Checklist[]; invalid: number; refresh: () => Promise<void>;
  notify: (message: string, failure?: boolean) => void;
} | null>(null)

export function useWorkspace() {
  const value = useContext(context)
  if (!value) throw new Error('Workspace provider is missing.')
  return value
}

let initializing: Promise<void> | undefined
function initialize() {
  return initializing ??= seedDemo(true).then(() => undefined)
    .catch(error => { initializing = undefined; throw error })
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient()
  const [notice, setNotice] = useState<{ message: string; failure: boolean }>()
  const workspace = useQuery({ queryKey: ['workspace'], queryFn: async () => {
    await initialize()
    const [data, saved] = await Promise.all([repository.list(), getChecklists()])
    return { ...data, checklists: saved }
  }, retry: false })
  const refresh = () => client.invalidateQueries({ queryKey: ['workspace'] })
  if (!workspace.data && !workspace.error) return <div className="boot" role="status"><span className="spinner" /> Opening InspectFlow…</div>
  return <context.Provider value={{
    records: workspace.data?.records ?? [], checklists: workspace.data?.checklists ?? [], invalid: workspace.data?.invalid ?? 0,
    refresh, notify: (message, failure = false) => setNotice({ message, failure }),
  }}>
    {workspace.error && <div className="boot-warning" role="alert">Workspace initialization failed. {workspace.error.message} <button onClick={() => void workspace.refetch()}>Retry</button></div>}
    {children}
    {notice && <div className={'toast ' + (notice.failure ? 'error' : '')} role={notice.failure ? 'alert' : 'status'}>
      <span>{notice.message}</span><button onClick={() => setNotice(undefined)} aria-label="Dismiss notification">×</button>
    </div>}
  </context.Provider>
}

export const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong.'

