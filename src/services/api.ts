export async function request(path: string, init?: RequestInit) {
  const result = await fetch('/api' + path, init)
  if (!result.ok) {
    const type = result.headers.get('content-type')
    const details = type?.includes('application/json') ? await result.json() : undefined
    throw new Error(typeof details?.error === 'string' ? details.error : 'Local backend request failed (' + result.status + ').')
  }
  return result
}

export function jsonBody(method: 'POST' | 'PUT', body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

