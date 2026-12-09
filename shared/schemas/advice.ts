import { z } from 'zod'
export const advisoryRequest = z.discriminatedUnion('task', [
  z.object({ task: z.literal('recommend'), consent: z.literal(true), rule: z.string().min(1).max(500),
    finding: z.string().min(1).max(100), evidence: z.string().max(2500) }),
  z.object({ task: z.literal('translate'), consent: z.literal(true), text: z.string().min(1).max(4000), target: z.enum(['en', 'ar']) }),
  z.object({ task: z.literal('verify-extraction'), consent: z.literal(true), field: z.string().min(1).max(100),
    value: z.string().max(2500), evidence: z.string().max(2500) }),
])
export const advisoryResult = z.object({ english: z.string().min(1).max(2500), arabic: z.string().min(1).max(2500) })

