import { useState } from 'react'
import { advisoryResult } from '../../shared/schemas/advice'
import type { Finding } from '../../shared/schemas/domain'
import { errorMessage } from '../hooks/workspace'
import { jsonBody, request } from '../services/api'

export function FindingAdvice({ finding }: { finding: Finding }) {
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [advice, setAdvice] = useState<{ english: string; arabic: string }>()
  const [error, setError] = useState('')
  return <details><summary>Request Gemini advice</summary>
    <form className="form-body nested-form" onSubmit={async event => {
      event.preventDefault()
      setBusy(true)
      setError('')
      try {
        const response = await request('/advice', { ...jsonBody('POST', { task: 'recommend', rule: finding.rule, finding: finding.outcome,
          consent, evidence: finding.evidence.slice(0, 2500) }), signal: AbortSignal.timeout(55000) })
        setAdvice(advisoryResult.parse((await response.json()).advice))
      } catch (cause) { setError(errorMessage(cause)) }
      finally { setBusy(false) }
    }}>
      <p className="muted">This sends the finding and evidence excerpt to Google Gemini for bilingual advice.</p>
      <label className="checkbox"><input type="checkbox" checked={consent} onChange={event => setConsent(event.target.checked)} required/> I consent to sending this evidence.</label>
      <button className="button secondary" disabled={!consent || busy}>{busy ? 'Requesting…' : 'Generate advisory text'}</button>
      {error && <p role="alert">{error}</p>}
      {advice && <div role="status"><p>{advice.english}</p><p dir="rtl" lang="ar">{advice.arabic}</p></div>}
    </form>
  </details>
}

