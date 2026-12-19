import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Play, Square, Settings2, LayoutGrid, Rows3, Grid3x3, Video, Plus, RefreshCw, CircleDot } from 'lucide-react'
import clsx from 'clsx'
import { api, fmtDate } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { listVideoInputs, useCamera } from '../../lib/camera'
import { Badge, Empty, ErrorBox, PageHeader, PageLoader, useAsync, useToast } from '../../components/ui'

const PUSH = ['browser', 'mobile']

function Overlay({ results }: { results?: any[] }) {
  if (!results?.length) return null
  return (
    <div className="pointer-events-none absolute inset-0">
      {results.map(r => {
        const [x1, y1, x2, y2] = r.bbox
        const color = r.status === 'identified' ? '#10b981' : r.status === 'review' ? '#f59e0b' : '#ef4444'
        return (
          <div key={r.track_id} className="absolute border-2" style={{ left: `${x1 * 100}%`, top: `${y1 * 100}%`, width: `${(x2 - x1) * 100}%`, height: `${(y2 - y1) * 100}%`, borderColor: color }}>
            <span className="absolute -top-5 left-0 whitespace-nowrap rounded px-1 text-[10px] font-semibold text-white" style={{ background: color }}>
              {r.status === 'unknown' ? 'Unknown' : `${r.sku} ${Math.round(r.confidence * 100)}%`}{r.counted ? ' ✓' : ''}
            </span>
          </div>)
      })}
    </div>
  )
}

export function CameraTile({ cam, onChanged, large }: { cam: any; onChanged: () => void; large?: boolean }) {
  const { can } = useAuth()
  const toast = useToast()
  const isPush = PUSH.includes(cam.connection_type)
  const local = useCamera()
  const [inputs, setInputs] = useState<MediaDeviceInfo[]>([])
  const [inputId, setInputId] = useState<string>(cam.browser_device_id || '')
  const [live, setLive] = useState<any>(cam.live)
  const [recent, setRecent] = useState<any[]>([])
  const [tick, setTick] = useState(Date.now())
  const [monitoring, setMonitoring] = useState<boolean>(cam.monitoring)
  const [busy, setBusy] = useState(false)
  const sending = useRef(false)
  const gateway = cam.connection_type === 'gateway'

  // local preview for browser cameras
  useEffect(() => {
    if (!isPush) return
    local.start(inputId || undefined).then(async ok => { if (ok) setInputs(await listVideoInputs()) })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inputId, isPush])

  // push frames while monitoring (browser cameras)
  useEffect(() => {
    if (!isPush || !monitoring || !local.active) return
    const interval = Math.max(200, 1000 / (cam.process_fps || 2))
    const t = setInterval(async () => {
      if (sending.current) return
      sending.current = true
      try {
        const blob = await local.capture(960, 0.8)
        if (!blob) return
        const fd = new FormData(); fd.append('file', blob, 'frame.jpg')
        const r = await api.post(`/capture/cameras/${cam.id}/frame`, fd)
        if (r.live) setLive(r.live)
      } catch (e: any) { if (e.status === 409) setMonitoring(false) } finally { sending.current = false }
    }, interval)
    return () => clearInterval(t)
  }, [isPush, monitoring, local.active, cam.id, cam.process_fps, local])

  // poll live results (+ snapshot for network cameras)
  const poll = useCallback(async () => {
    try { const r = await api.get(`/capture/cameras/${cam.id}/live`); setLive(r.live); setRecent(r.recent); setMonitoring(r.camera.monitoring) } catch { /* transient */ }
    if (!isPush) setTick(Date.now())
  }, [cam.id, isPush])
  useEffect(() => { poll(); const t = setInterval(poll, monitoring ? 1500 : 5000); return () => clearInterval(t) }, [poll, monitoring])

  const toggle = async () => {
    setBusy(true)
    try {
      if (monitoring) { await api.post(`/capture/cameras/${cam.id}/stop`); setMonitoring(false); setLive(null) }
      else {
        if (isPush && !local.active) { toast.err('Open the camera first (allow camera permission).'); return }
        if (isPush) await api.post(`/devices/${cam.device_id}/connection`, undefined, { event: 'connected', message: 'Browser camera opened' }).catch(() => {})
        await api.post(`/capture/cameras/${cam.id}/start`); setMonitoring(true)
      }
      onChanged()
    } catch (e) { toast.err(e) } finally { setBusy(false) }
  }
  const last = recent[0]
  return (
    <div className="card flex flex-col overflow-hidden">
      <div className="flex items-center gap-2 border-b border-slate-100 px-3 py-2">
        <span className={clsx('h-2.5 w-2.5 rounded-full', monitoring ? 'animate-pulse bg-emerald-500' : cam.status === 'error' ? 'bg-red-500' : cam.status === 'online' ? 'bg-sky-500' : 'bg-slate-300')} />
        <div className="min-w-0 flex-1"><div className="truncate text-sm font-semibold">{cam.name}</div><div className="truncate text-[11px] text-slate-500">{cam.code} · {cam.device_type.toUpperCase()} · {cam.location || 'No location'}</div></div>
        <Badge>{monitoring ? 'monitoring' : cam.status}</Badge>
      </div>
      <div className={clsx('relative bg-black', large ? 'aspect-video' : 'aspect-video')}>
        {isPush ? <video ref={local.videoRef} playsInline muted className="h-full w-full object-contain" /> :
          gateway && !monitoring ? <div className="grid h-full place-items-center text-xs text-slate-400">Streams through the Device Gateway. Start monitoring to see frames.</div> :
            <img src={`/api/v1/cameras/${cam.id}/snapshot?t=${tick}`} alt={`${cam.name} preview`} className="h-full w-full object-contain" onError={e => ((e.target as HTMLImageElement).style.opacity = '0.2')} onLoad={e => ((e.target as HTMLImageElement).style.opacity = '1')} />}
        <Overlay results={monitoring ? live?.results : undefined} />
        {monitoring && <span className="absolute left-2 top-2 flex items-center gap-1 rounded bg-red-600 px-1.5 py-0.5 text-[10px] font-bold text-white"><CircleDot className="h-3 w-3" />LIVE AI</span>}
        {isPush && local.error && <div className="absolute inset-0 grid place-items-center p-4 text-center text-xs text-amber-200">{local.error}</div>}
      </div>
      {isPush && inputs.length > 1 && (
        <select className="input rounded-none border-x-0 text-xs" value={inputId} onChange={e => setInputId(e.target.value)} aria-label="Camera on this device">
          <option value="">Default camera</option>{inputs.map((d, i) => <option key={d.deviceId || i} value={d.deviceId}>{d.label || `Camera ${i + 1}`}</option>)}
        </select>)}
      <div className="min-h-[64px] border-t border-slate-100 px-3 py-2 text-xs">
        {last ? (
          <div className="grid grid-cols-2 gap-x-3 gap-y-0.5">
            <span className="text-slate-500">Product</span><span className="truncate font-medium">{last.product ? last.product.name : 'Unknown object'}</span>
            <span className="text-slate-500">SKU · Confidence</span><span>{last.product?.sku || '—'} · {Math.round(last.confidence * 100)}%</span>
            <span className="text-slate-500">Movement</span><span>{last.movement ? <Badge>{last.movement}</Badge> : <Badge>{last.status}</Badge>} {last.stock_transaction_id ? 'Qty 1' : ''}</span>
            <span className="text-slate-500">Time</span><span>{fmtDate(last.created_at)}</span>
          </div>) : <span className="text-slate-400">No identifications yet on this camera</span>}
      </div>
      <div className="flex gap-2 border-t border-slate-100 p-2">
        {can('capture.manage') && <button className={monitoring ? 'btn-danger btn-sm flex-1' : 'btn-primary btn-sm flex-1'} disabled={busy} onClick={toggle}>{monitoring ? <><Square className="h-3.5 w-3.5" />Stop</> : <><Play className="h-3.5 w-3.5" />Start</>}</button>}
        {can('devices.manage') && <Link className="btn-secondary btn-sm" to={`/devices/cameras/${cam.id}`}><Settings2 className="h-3.5 w-3.5" />Settings</Link>}
      </div>
    </div>
  )
}

export default function Capture() {
  const cams = useAsync(() => api.get('/cameras'))
  const recent = useAsync(() => api.get('/capture/recent', { limit: 25 }))
  const [cols, setCols] = useState(2)
  useEffect(() => { const t = setInterval(recent.reload, 3000); return () => clearInterval(t) }, [recent.reload])
  if (cams.loading && !cams.data) return <PageLoader />
  if (cams.error) return <ErrorBox error={cams.error} onRetry={cams.reload} />
  const grid = { 1: 'grid-cols-1', 2: 'grid-cols-1 md:grid-cols-2', 3: 'grid-cols-1 md:grid-cols-2 xl:grid-cols-3' }[cols]
  return (
    <div>
      <PageHeader title="Start Capture · Live Monitoring" subtitle="Each camera runs independently. AI processing happens in the background worker."
        actions={<>
          <div className="flex rounded-lg border border-slate-300 bg-white">{[[1, Rows3], [2, LayoutGrid], [3, Grid3x3]].map(([n, I]: any) => <button key={n} className={clsx('px-2.5 py-1.5', cols === n && 'bg-slate-100')} onClick={() => setCols(n)} aria-label={`${n} per row`}><I className="h-4 w-4" /></button>)}</div>
          <Link to="/devices/cameras/new" className="btn-primary"><Plus className="h-4 w-4" />Add camera</Link></>} />
      {cams.data.length === 0 ? <Empty icon={<Video className="h-7 w-7" />} title="No cameras registered" text="Add a CCTV/IP camera, NVR/DVR channel, USB camera, laptop webcam or phone camera to start monitoring." action={<Link to="/devices/cameras/new" className="btn-primary">Add camera</Link>} /> : (
        <div className="grid gap-5 2xl:grid-cols-4">
          <div className={clsx('grid gap-4 2xl:col-span-3', grid)}>{cams.data.map((c: any) => <CameraTile key={c.id} cam={c} onChanged={cams.reload} />)}</div>
          <div className="card h-fit">
            <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3"><h3 className="text-sm font-semibold">Live identification feed</h3><button className="btn-ghost p-1" onClick={recent.reload} aria-label="Refresh"><RefreshCw className="h-4 w-4" /></button></div>
            <ul className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto">
              {(recent.data || []).length === 0 && <li className="p-6 text-center text-sm text-slate-400">Waiting for detections…</li>}
              {(recent.data || []).map((d: any) => (
                <li key={d.id} className="flex gap-3 p-3 text-xs">
                  {d.image_url ? <img src={d.image_url} alt="" className="h-12 w-12 rounded object-cover" /> : <div className="h-12 w-12 rounded bg-slate-100" />}
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-medium">{d.product ? d.product.name : 'Unknown object'}</div>
                    <div className="text-slate-500">{d.product?.sku || '—'} · {Math.round(d.confidence * 100)}% · {d.camera_code}</div>
                    <div className="mt-0.5 flex items-center gap-1"><Badge>{d.status}</Badge>{d.movement && <Badge>{d.movement}</Badge>}<span className="text-slate-400">{new Date(d.created_at).toLocaleTimeString()}</span></div>
                  </div>
                </li>))}
            </ul>
          </div>
        </div>)}
    </div>
  )
}

export function MobileCamera() {
  const toast = useToast()
  const cams = useAsync(() => api.get('/cameras'))
  const [sel, setSel] = useState('')
  const [creating, setCreating] = useState(false)
  const pushCams = (cams.data || []).filter((c: any) => PUSH.includes(c.connection_type))
  useEffect(() => { if (!sel && pushCams[0]) setSel(pushCams[0].id) }, [pushCams, sel])
  const createPhoneCam = async () => {
    setCreating(true)
    try {
      const ua = navigator.userAgent
      const type = /iPhone|iPad/i.test(ua) ? 'iphone' : /Android/i.test(ua) ? 'android' : 'webcam'
      const c = await api.post('/cameras', { name: `${type === 'iphone' ? 'iPhone' : type === 'android' ? 'Android' : 'Browser'} camera`, device_type: type, connection_type: 'mobile', location: 'Mobile' })
      await cams.reload(); setSel(c.id); toast.ok('This phone is registered as a camera for your company')
    } catch (e) { toast.err(e) } finally { setCreating(false) }
  }
  const cam = pushCams.find((c: any) => c.id === sel)
  return (
    <div className="mx-auto max-w-xl">
      <PageHeader title="Mobile Camera" subtitle="Use this phone's camera for identification and stock monitoring while this page stays open." />
      <div className="mb-3 flex gap-2">
        <select className="input" value={sel} onChange={e => setSel(e.target.value)}><option value="">Select camera…</option>{pushCams.map((c: any) => <option key={c.id} value={c.id}>{c.name} · {c.code}</option>)}</select>
        <button className="btn-secondary" disabled={creating} onClick={createPhoneCam}><Plus className="h-4 w-4" />Register this phone</button>
      </div>
      {cam ? <CameraTile key={cam.id} cam={cam} onChanged={cams.reload} large /> : <Empty title="No phone camera selected" text="Register this phone as a camera, then press Start to begin monitoring." />}
      <p className="mt-3 text-xs text-slate-500">Browsers only allow camera use while this page is open and the screen is on. For 24/7 monitoring use a fixed CCTV/IP camera or the Device Gateway. To add product images from this phone use Product Gallery → Train Object.</p>
    </div>
  )
}
