export async function openPDF(blob: Blob) {
  const [pdfjs, workerPath] = await Promise.all([import('pdfjs-dist'), import('pdfjs-dist/build/pdf.worker.min.mjs?url')])
  pdfjs.GlobalWorkerOptions.workerSrc = workerPath.default
  return pdfjs.getDocument({ data: new Uint8Array(await blob.arrayBuffer()), useSystemFonts: true })
}
