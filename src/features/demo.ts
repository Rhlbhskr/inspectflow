import { z } from 'zod'
import { request } from '../services/api'

export async function seedDemo(onlyNew = false) {
  const result = await request('/workspace/seed?only_new=' + onlyNew, { method: 'POST' })
  return z.object({ count: z.number().int().nonnegative() }).parse(await result.json()).count
}

