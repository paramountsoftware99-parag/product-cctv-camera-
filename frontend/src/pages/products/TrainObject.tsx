import { useEffect, useRef, useState } from 'react'
import { Camera, ImagePlus, RotateCcw, Trash2, Upload, Aperture, Loader2 } from 'lucide-react'
import { api } from '../../lib/api'
import { listVideoInputs, useCamera } from '../../lib/camera'
import { Confirm, Field, Modal, useToast } from '../../components/ui'

type Shot = { id: string; blob: Blob; url: string; name: string }
const MAX_MB = 10
const TYPES = ['image/jpeg', 'image/png', 'image/webp', 'image/bmp']

async function hashBlob(b: Blob) {
  if (!crypto?.subtle) return `${b.size}-${Math.random()}`
  const buf = await crypto.subtle.digest('SHA-256', await b.arrayBuffer())
  return Array.from(new Uint8Array(buf)).map(x => x.toString(16).padStart(2, '0')).join('')
}

export function useShots() {
  const [shots, setShots] = useState<Shot[]>([])
  const hashes = useRef(new Set<string>())
  const add = async (blob: Blob, name: string): Promise<string | null> => {
    if (!TYPES.includes(blob.type)) return `${name}: unsupported format (use JPG, PNG, WEBP or BMP)`
    if (blob.size > MAX_MB * 1024 * 1024) return `${name}: larger than ${MAX_MB} MB`
    const h = await hashBlob(blob)
    if (hashes.current.has(h)) return `${name}: duplicate image skipped`
    hashes.current.add(h)
    setShots(s => [...s, { id: h, blob, url: URL.createObjectURL(blob), name }])
    return null
  }
  const remove = (id: string) => { hashes.current.delete(id); setShots(s => s.filter(x => x.id !== id)) }
  const clear = () => { setShots(s => { s.forEach(x => URL.revokeObjectURL(x.url)); return [] }); hashes.current.clear() }
  return { shots, add, remove, clear }
}

export function CameraCapture({ onShot }: { onShot: (b: Blob) => void }) {
  const cam = useCamera()
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([])
  const [registered, setRegistered] = useState<any[]>([])
  const [dev, setDev] = useState('')
  const [last, setLast] = useState<string | null>(null)
  const [pullCam, setPullCam] = useState<string>('')
  const [snapTick, setSnapTick] = useState(0)
  useEffect(() => {
    cam.start().then(async ok => { if (ok) setDevices(await listVideoInputs()) })
    api.get('/cameras').then(cs => setRegistered(cs.filter((c: any) => c.pull_stream))).catch(() => {})
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])
  const choose = async (v: string) => {
    setDev(v); setPullCam('')
    if (v.startsWith('cctv:')) { cam.stop(); setPullCam(v.slice(5)); return }
    await cam.start(v || undefined)
  }
  const shoot = async () => {
    let b: Blob | null = null
    if (pullCam) {
      const r = await fetch(`/api/v1/cameras/${pullCam}/snapshot?t=${Date.now()}`, { credentials: 'include' })
      if (r.ok) b = await r.blob()
    } else b = await cam.capture(1600, 0.92)
    if (b) { onShot(b); setLast(URL.createObjectURL(b)) }
  }
  return (
    <div className="space-y-3">
      <Field label="Camera">
        <select className="input" value={dev} onChange={e => choose(e.target.value)}>
          <option value="">Default (rear camera on phones)</option>
          {devices.map((d, i) => <option key={d.deviceId || i} value={d.deviceId}>{d.label || `Camera ${i + 1}`} (this device)</option>)}
          {registered.map(c => <option key={c.id} value={`cctv:${c.id}`}>{c.name} · {c.code} ({c.device_type.toUpperCase()})</option>)}
        </select>
      </Field>
      <div className="relative aspect-video overflow-hidden rounded-lg bg-black">
        {pullCam ? <img key={snapTick} src={`/api/v1/cameras/${pullCam}/snapshot?t=${snapTick}`} className="h-full w-full object-contain" alt="Camera preview" onLoad={() => setTimeout(() => setSnapTick(Date.now()), 1500)} />
          : <video ref={cam.videoRef} playsInline muted className="h-full w-full object-contain" />}
        {last && <img src={last} alt="Last capture" className="absolute bottom-2 right-2 h-16 rounded border-2 border-white shadow" />}
      </div>
      {cam.error && !pullCam && <p className="rounded-lg bg-amber-50 p-2.5 text-sm text-amber-800">{cam.error}</p>}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="btn-primary" onClick={shoot} disabled={!cam.active && !pullCam}><Aperture className="h-4 w-4" />Capture image</button>
        <button type="button" className="btn-secondary" onClick={() => choose(dev)}><RotateCcw className="h-4 w-4" />Restart camera</button>
      </div>
      <p className="text-xs text-slate-500">Tip: capture 5–10 images from different angles, distances and lighting for reliable identification. Remove a thumbnail to retake it.</p>
    </div>
  )
}

export function ShotGrid({ shots, onRemove }: { shots: Shot[]; onRemove: (id: string) => void }) {
  if (!shots.length) return null
  return (
    <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
      {shots.map(s => (
        <div key={s.id} className="relative">
          <img src={s.url} alt={s.name} className="aspect-square w-full rounded-lg object-cover" />
          <button type="button" aria-label="Remove image" onClick={() => onRemove(s.id)} className="absolute right-1 top-1 rounded-full bg-white/90 p-1 text-red-600 shadow"><Trash2 className="h-3.5 w-3.5" /></button>
        </div>))}
    </div>
  )
}

export async function uploadShots(productId: string, shots: { blob: Blob; name: string }[], source: string) {
  const fd = new FormData()
  shots.forEach((s, i) => fd.append('files', s.blob, s.name || `image-${i}.jpg`))
  fd.append('source', source)
  return api.post(`/products/${productId}/images`, fd)
}

// Train Object: capture or upload images, then save a new product (or add images to an existing one).
export default function TrainObject({ open, onClose, onSaved, productId }: { open: boolean; onClose: () => void; onSaved: (p: any) => void; productId?: string }) {
  const toast = useToast()
  const [mode, setMode] = useState<'choose' | 'camera' | 'upload'>('choose')
  const { shots, add, remove, clear } = useShots()
  const [cats, setCats] = useState<any[]>([])
  const [form, setForm] = useState({ sku: '', name: '', colour: '', category_id: '', subcategory_id: '', description: '' })
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  const [train, setTrain] = useState(true)
  useEffect(() => {
    if (open) { setMode('choose'); clear(); setForm({ sku: '', name: '', colour: '', category_id: '', subcategory_id: '', description: '' }); api.get('/categories').then(setCats).catch(() => {}) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open])
  const subs = cats.find(c => c.id === form.category_id)?.subcategories || []
  const onFiles = async (files: FileList | null) => {
    if (!files) return
    const errs: string[] = []
    for (const f of Array.from(files)) { const e = await add(f, f.name); if (e) errs.push(e) }
    if (errs.length) toast.err(errs.join(' · '))
  }
  const save = async () => {
    setBusy(true)
    try {
      let pid = productId
      if (!pid) {
        const p = await api.post('/products', { ...form, category_id: form.category_id || null, subcategory_id: form.subcategory_id || null, colour: form.colour || null, description: form.description || null })
        pid = p.id
      }
      const res = await uploadShots(pid!, shots, mode === 'camera' ? 'camera' : 'upload')
      if (res.skipped?.length) toast.info(`${res.skipped.length} image(s) skipped: ${res.skipped.map((s: any) => s.reason).join('; ')}`)
      if (train) { try { await api.post('/ai/train', { product_id: pid }); toast.ok('Saved to the gallery. AI training has been queued.') } catch (e) { toast.err(e) } }
      else toast.ok('Object saved to the product gallery')
      setConfirm(false); onSaved(res.product); onClose()
    } catch (e) { toast.err(e); setConfirm(false) } finally { setBusy(false) }
  }
  const canSave = shots.length > 0 && (productId || (form.sku.trim() && form.name.trim()))
  return (
    <>
      <Modal open={open} onClose={onClose} size="lg" title={productId ? 'Add reference images' : 'Train Object'}
        footer={mode !== 'choose' && <>
          <label className="mr-auto flex items-center gap-2 text-sm"><input type="checkbox" checked={train} onChange={e => setTrain(e.target.checked)} />Start AI training after saving</label>
          <button className="btn-secondary" onClick={() => setMode('choose')}>Back</button>
          <button className="btn-primary" disabled={!canSave} onClick={() => setConfirm(true)}>Save object ({shots.length})</button></>}>
        {mode === 'choose' && (
          <div className="grid gap-3 sm:grid-cols-2">
            <button className="card flex flex-col items-center gap-2 p-8 hover:border-brand-400 hover:bg-brand-50" onClick={() => setMode('camera')}>
              <Camera className="h-10 w-10 text-brand-600" /><span className="font-semibold">Camera</span><span className="text-center text-xs text-slate-500">Laptop webcam, USB camera, Android/iPhone camera or a registered CCTV camera</span></button>
            <button className="card flex flex-col items-center gap-2 p-8 hover:border-brand-400 hover:bg-brand-50" onClick={() => setMode('upload')}>
              <ImagePlus className="h-10 w-10 text-brand-600" /><span className="font-semibold">Upload From Gallery</span><span className="text-center text-xs text-slate-500">Computer files, Android gallery or iPhone Photos</span></button>
          </div>)}
        {mode !== 'choose' && (
          <div className="space-y-4">
            {mode === 'camera' ? <CameraCapture onShot={b => add(b, `capture-${Date.now()}.jpg`).then(e => { if (e) toast.err(e) })} /> : (
              <label className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed border-slate-300 p-8 text-center hover:border-brand-400">
                <Upload className="h-8 w-8 text-slate-400" /><span className="text-sm font-medium">Choose images</span><span className="text-xs text-slate-500">JPG, PNG, WEBP or BMP · up to {MAX_MB} MB each · multiple allowed</span>
                <input type="file" accept="image/*" multiple className="hidden" onChange={e => { onFiles(e.target.files); e.target.value = '' }} />
              </label>)}
            <ShotGrid shots={shots} onRemove={remove} />
            {!productId && (
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Product SKU *"><input className="input" value={form.sku} onChange={e => setForm({ ...form, sku: e.target.value })} placeholder="TILE-001" /></Field>
                <Field label="Product name *"><input className="input" value={form.name} onChange={e => setForm({ ...form, name: e.target.value })} placeholder="Tile Model A" /></Field>
                <Field label="Category"><select className="input" value={form.category_id} onChange={e => setForm({ ...form, category_id: e.target.value, subcategory_id: '' })}><option value="">—</option>{cats.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
                <Field label="Subcategory"><select className="input" value={form.subcategory_id} onChange={e => setForm({ ...form, subcategory_id: e.target.value })} disabled={!subs.length}><option value="">—</option>{subs.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></Field>
                <Field label="Colour"><input className="input" value={form.colour} onChange={e => setForm({ ...form, colour: e.target.value })} /></Field>
              </div>)}
          </div>)}
      </Modal>
      <Confirm open={confirm} title="Save object" message="Are you sure you want to save object?" confirmText="Yes, Save" busy={busy} onCancel={() => setConfirm(false)} onConfirm={save} />
      {busy && <div className="fixed inset-0 z-[60] grid place-items-center bg-white/40"><Loader2 className="h-8 w-8 animate-spin text-brand-600" /></div>}
    </>
  )
}
