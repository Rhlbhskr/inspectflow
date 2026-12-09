export const MIME_TYPES = ['application/pdf', 'image/jpeg', 'image/png'] as const
export type SupportedMime = typeof MIME_TYPES[number]
export const LOCAL_MAX = 20 * 1024 * 1024
export const AI_MAX = 3 * 1024 * 1024

export function detectMime(bytes: Uint8Array): SupportedMime | undefined {
  const match = (signature: number[]) => signature.every((byte, index) => bytes[index] === byte)
  if (match([37, 80, 68, 70, 45])) return 'application/pdf'
  if (match([137, 80, 78, 71, 13, 10, 26, 10])) return 'image/png'
  if (match([255, 216, 255])) return 'image/jpeg'
}

export function safeName(name: string) {
  return name.normalize('NFKC').replace(/[<>:"/\\|?*\p{Cc}\p{Cf}]/gu, '_').replace(/^[. ]+|[. ]+$/g, '').slice(0, 140) || 'document'
}

