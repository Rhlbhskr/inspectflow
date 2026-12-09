import type { Inspection } from '../../shared/schemas/domain'
import { safeName } from '../../shared/files'
import { request } from './api'
import { download } from './download'

export async function generate(record: Inspection, format: 'pdf' | 'docx' | 'xlsx' | 'zip') {
  const result = await request('/inspections/' + encodeURIComponent(record.id) + '/reports/' + format, {
    method: 'POST', signal: AbortSignal.timeout(190_000),
  })
  download(safeName(record.reference) + '.' + format, await result.blob())
}

