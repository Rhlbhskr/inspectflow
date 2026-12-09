export function download(name: string, data: Blob | string | Uint8Array<ArrayBuffer>, type = 'application/octet-stream') {
  const file = data instanceof Blob ? data : new Blob([data], { type })
  const url = URL.createObjectURL(file)
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}
export function downloadJSON(name: string, value: unknown) { download(name, JSON.stringify(value, null, 2), 'application/json') }
export const safeCell = (value: string) => /^[\s\u200b\ufeff]*[=+\-@]|^[\t\r\n]/u.test(value) ? "'" + value : value
export function downloadCSV(name: string, rows: (string | number | null)[][]) {
  const text = rows.map(row => row.map(value => '"' + (typeof value === 'string' ? safeCell(value) : String(value ?? '')).replaceAll('"', '""') + '"').join(',')).join('\r\n')
  download(name, '\uFEFF' + text, 'text/csv;charset=utf-8')
}

