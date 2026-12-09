import { afterEach, expect, it, vi } from 'vitest'
import { jsonBody, request } from '../../src/services/api'

afterEach(() => vi.unstubAllGlobals())

it('shows the safe backend error for a conflicting write', async () => {
  const fetch = vi.fn().mockResolvedValue(Response.json({ error: 'The inspection changed. Reload it before saving.' }, { status: 409 }))
  vi.stubGlobal('fetch', fetch)
  await expect(request('/inspections/test', jsonBody('PUT', { expected: 'old' }))).rejects.toThrow('The inspection changed')
  expect(fetch).toHaveBeenCalledWith('/api/inspections/test', expect.objectContaining({ method: 'PUT' }))
})

it('handles a local backend outage', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('unavailable', { status: 502 })))
  await expect(request('/status')).rejects.toThrow('Local backend request failed (502).')
})

