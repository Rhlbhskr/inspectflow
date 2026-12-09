import { useEffect, useRef, useState } from 'react'
import { ChevronLeft, ChevronRight, Download, RotateCw, ZoomIn, ZoomOut } from 'lucide-react'
import type { PDFDocumentLoadingTask, PDFDocumentProxy, RenderTask } from 'pdfjs-dist'
import type { DocumentRecord, Region } from '../../shared/schemas/domain'
import { repository } from '../storage/repository'
import { download } from '../services/download'
import { openPDF } from '../services/pdf'

function PDFPreview({ blob, name, zoom }: { blob: Blob; name: string; zoom: number }) {
  const [pdf, setPdf] = useState<PDFDocumentProxy>()
  const [page, setPage] = useState(1)
  const [error, setError] = useState('')
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    let cancelled = false
    let load: PDFDocumentLoadingTask | undefined
    void (async () => {
      load = await openPDF(blob)
      if (cancelled) { await load.destroy(); return }
      const value = await load.promise
      if (!cancelled) setPdf(value)
    })().catch(() => { if (!cancelled) setError('Unable to open PDF preview. Download the original file to inspect it.') })
    return () => {
      cancelled = true
      void load?.destroy().catch(() => undefined)
    }
  }, [blob])
  useEffect(() => {
    if (!pdf || !canvas.current) return
    let cancelled = false
    let task: RenderTask | undefined
    const target = canvas.current
    void (async () => {
      const entry = await pdf.getPage(page)
      if (cancelled) return
      const base = entry.getViewport({ scale: 1 })
      const viewport = entry.getViewport({ scale: Math.min(2.25, 840 * zoom / base.width, 2200 / base.height) })
      target.width = Math.ceil(viewport.width)
      target.height = Math.ceil(viewport.height)
      task = entry.render({ canvas: target, viewport })
      await task.promise
    })().catch(() => { if (!cancelled) setError('Unable to render this PDF page.') })
    return () => { cancelled = true; task?.cancel() }
  }, [pdf, page, zoom])
  if (error) return <p role="alert">{error}</p>
  if (!pdf) return <p role="status">Opening PDF…</p>
  return <div className="pdf-preview">
    <div className="actions preview-toolbar">
      <button className="icon-button" aria-label="Previous PDF page" disabled={page === 1} onClick={() => setPage(page - 1)}><ChevronLeft size={17}/></button>
      <span role="status">Page {page} of {pdf.numPages}</span>
      <button className="icon-button" aria-label="Next PDF page" disabled={page === pdf.numPages} onClick={() => setPage(page + 1)}><ChevronRight size={17}/></button>
    </div>
    <canvas ref={canvas} role="img" aria-label={name + ', page ' + page} style={{ width: zoom * 100 + '%' }}/>
  </div>
}

export function DocumentView({ item, update, regions }: { item: DocumentRecord; update?: (item: DocumentRecord) => void; regions?: Region[] }) {
  const [asset, setAsset] = useState<{ blob: Blob; url: string }>()
  const [problem, setProblem] = useState('')
  const [zoom, setZoom] = useState(1)
  const [showRegions, setShowRegions] = useState(true)
  useEffect(() => {
    let stopped = false
    let url: string | undefined
    void repository.blob(item.id).then(blob => {
      if (stopped) return
      if (!blob) { setProblem('The source file is missing in this browser.'); return }
      url = URL.createObjectURL(blob)
      setAsset({ url, blob })
    }).catch(() => { if (!stopped) setProblem('The source file could not be loaded.') })
    return () => { stopped = true; if (url) URL.revokeObjectURL(url) }
  }, [item.id])
  const image = item.mime.startsWith('image/')
  return <div className="preview">
    <div className="preview-toolbar">
      <strong>{item.name}</strong>
      <div className="actions">
        <>
          <button className="icon-button" aria-label="Zoom out" onClick={() => setZoom(Math.max(0.5, zoom - 0.25))}><ZoomOut size={18}/></button>
          <button className="icon-button" aria-label="Zoom in" onClick={() => setZoom(Math.min(3, zoom + 0.25))}><ZoomIn size={18}/></button>
          {image && update && <button className="icon-button" aria-label="Rotate image" onClick={() => update({ ...item, rotation: (item.rotation + 90) % 360 })}><RotateCw size={18}/></button>}
        </>
        <button className="icon-button" aria-label="Download source file" disabled={!asset} onClick={() => asset && download(item.name, asset.blob)}><Download size={18}/></button>
      </div>
    </div>
    <div className="preview-stage">
      {problem ? <p role="alert">{problem}</p> : !asset ? <p role="status">Loading preview…</p> : image
        ? <div className="source-image" style={{ width: zoom * 100 + '%', transform: 'rotate(' + item.rotation + 'deg)' }}>
          <img src={asset.url} alt={'Original document ' + item.name}
            style={{ filter: (item.grayscale ? 'grayscale(1) ' : '') + (item.contrast ? 'contrast(1.6)' : '') }}/>
          {showRegions && regions?.map((region, index) => <span key={index} className="ocr-polygon" aria-hidden="true"
            style={{ clipPath: 'polygon(' + region.points.map(([x, y]) => (x * 100) + '% ' + (y * 100) + '%').join(', ') + ')' }}/>)}
        </div>
        : <PDFPreview key={item.id} blob={asset.blob} name={item.name} zoom={zoom}/>}
    </div>
    {image && !!regions?.length && <div className="preview-toolbar"><label className="checkbox"><input type="checkbox" checked={showRegions}
      onChange={event => setShowRegions(event.target.checked)}/> Show OCR regions ({regions.length})</label></div>}
    {image && update && <div className="preview-toolbar">
      <label className="checkbox"><input type="checkbox" checked={item.grayscale} onChange={event => update({ ...item, grayscale: event.target.checked })}/> Grayscale</label>
      <label className="checkbox"><input type="checkbox" checked={item.contrast} onChange={event => update({ ...item, contrast: event.target.checked })}/> Enhance contrast</label>
    </div>}
  </div>
}

