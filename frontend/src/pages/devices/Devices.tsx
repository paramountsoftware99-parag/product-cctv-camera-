import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Bluetooth, Camera, Copy, KeyRound, Loader2, Plug, Plus, Radar, RotateCcw, Save, ScanLine, Trash2, Usb, Wifi, X, Router } from 'lucide-react'
import { api, fmtDate } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { listVideoInputs } from '../../lib/camera'
import { Badge, Confirm, Empty, ErrorBox, Field, Modal, PageHeader, PageLoader, Tabs, useAsync, useToast } from '../../components/ui'
import AreaEditor from './AreaEditor'

const CAM_TYPES: [string, string][] = [['cctv', 'CCTV camera'], ['nvr', 'NVR channel'], ['dvr', 'DVR channel'], ['ip', 'IP camera'], ['wifi', 'Wi-Fi camera'], ['webcam', 'Laptop webcam'], ['usb', 'USB camera'], ['android', 'Android phone'], ['iphone', 'iPhone']]
const CONN: [string, string, string][] = [
  ['rtsp', 'RTSP stream', 'Server reads the stream. Use for CCTV, IP, Wi-Fi cameras and NVR/DVR channels reachable from the server.'],
  ['onvif', 'ONVIF', 'Server asks the camera for its stream address using ONVIF.'],
  ['http_mjpeg', 'HTTP MJPEG stream', 'Cameras that offer an MJPEG URL.'],
  ['http_snapshot', 'HTTP snapshot URL', 'Cameras that return a JPEG picture per request.'],
  ['browser', 'This browser (webcam / USB camera)', 'Frames are sent from the computer where Start Capture is open.'],
  ['mobile', 'Phone browser', 'Open Start Capture → Mobile Camera on the phone.'],
  ['gateway', 'Through Device Gateway', 'For cameras on a private shop/warehouse network the server cannot reach.'],
]
const PULL = ['rtsp', 'onvif', 'http_mjpeg', 'http_snapshot']
const icon = (t: string) => ({ bluetooth_scanner: <Bluetooth className="h-4 w-4" />, qr_scanner: <ScanLine className="h-4 w-4" />, barcode_scanner: <ScanLine className="h-4 w-4" />, gateway: <Router className="h-4 w-4" />, usb: <Usb className="h-4 w-4" />, wifi: <Wifi className="h-4 w-4" /> } as any)[t] || <Camera className="h-4 w-4" />

export function DeviceList() {
  const { can } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const [tab, setTab] = useState<'cameras' | 'other'>('cameras')
  const cams = useAsync(() => api.get('/cameras'))
  const devs = useAsync(() => api.get('/devices'))
  const [del, setDel] = useState<any>(null)
  const [newDev, setNewDev] = useState<any>(null)
  const [token, setToken] = useState<string | null>(null)
  const [testing, setTesting] = useState<string | null>(null)
  const others = (devs.data || []).filter((d: any) => !['cctv', 'nvr', 'dvr', 'ip', 'wifi', 'webcam', 'usb', 'android', 'iphone'].includes(d.device_type))
  const test = async (c: any) => { setTesting(c.id); try { const r = await api.post(`/cameras/${c.id}/test`); r.ok === false ? toast.err(r.message) : toast.ok(r.message); cams.reload() } catch (e) { toast.err(e) } finally { setTesting(null) } }
  const remove = async () => { try { await api.del(`/devices/${del.device_id || del.id}`); toast.ok('Deleted'); setDel(null); cams.reload(); devs.reload() } catch (e) { toast.err(e) } }
  const addDev = async () => { try { await api.post('/devices', newDev); toast.ok('Device added'); setNewDev(null); devs.reload() } catch (e) { toast.err(e) } }
  const issue = async (d: any) => { try { setToken((await api.post(`/devices/${d.id}/token`)).token); devs.reload() } catch (e) { toast.err(e) } }
  return (
    <div>
      <PageHeader title="Universal Device Management" subtitle="Cameras, NVR/DVR channels, phones, scanners and gateways"
        actions={can('devices.manage') && <>
          <Link to="/devices/discover" className="btn-secondary"><Radar className="h-4 w-4" />Discover</Link>
          <button className="btn-secondary" onClick={() => { setTab('other'); setNewDev({ name: '', device_type: 'barcode_scanner', connection_type: 'hid', location: '' }) }}><ScanLine className="h-4 w-4" />Add scanner / gateway</button>
          <Link to="/devices/cameras/new" className="btn-primary"><Plus className="h-4 w-4" />Add camera</Link></>} />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: 'cameras', label: `Cameras (${cams.data?.length ?? 0})` }, { key: 'other', label: `Scanners & gateways (${others.length})` }]} />
      {tab === 'cameras' ? (cams.error ? <ErrorBox error={cams.error} /> : !cams.data ? <PageLoader /> : cams.data.length === 0 ? <Empty title="No cameras" action={<Link to="/devices/cameras/new" className="btn-primary">Add camera</Link>} /> : (
        <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th>Camera ID</th><th>Name</th><th>Type</th><th>Connection</th><th>Location</th><th>IP address</th><th>Status</th><th>Last seen</th><th></th></tr></thead><tbody>
          {cams.data.map((c: any) => (
            <tr key={c.id}><td className="font-mono text-xs">{c.code}</td><td><Link className="font-medium text-brand-700 hover:underline" to={`/devices/cameras/${c.id}`}>{c.name}</Link></td><td>{c.device_type.toUpperCase()}</td><td>{c.connection_type}</td><td>{c.location || '—'}</td><td>{c.ip_address || '—'}</td>
              <td>{c.monitoring ? <Badge tone="green">monitoring</Badge> : <Badge>{c.status}</Badge>}</td><td>{fmtDate(c.last_seen_at)}</td>
              <td className="text-right">{c.pull_stream && <button className="btn-secondary btn-sm" disabled={testing === c.id} onClick={() => test(c)}>{testing === c.id ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Plug className="h-3.5 w-3.5" />}Test</button>}
                {' '}<button className="btn-secondary btn-sm" onClick={() => nav(`/devices/cameras/${c.id}`)}>Edit</button>
                {can('devices.manage') && <button className="btn-ghost btn-sm text-red-600" onClick={() => setDel(c)}><Trash2 className="h-3.5 w-3.5" /></button>}</td></tr>))}
        </tbody></table></div></div>)) : (
        others.length === 0 ? <Empty title="No scanners or gateways" text="USB and Bluetooth barcode/QR scanners act as keyboards and work in Stock Entry right away. Register them here to track them in reports. Add a Device Gateway for cameras on a private network." /> : (
          <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th>ID</th><th>Name</th><th>Type</th><th>Connection</th><th>Location</th><th>Status</th><th>Last seen</th><th></th></tr></thead><tbody>
            {others.map((d: any) => (
              <tr key={d.id}><td className="font-mono text-xs">{d.code}</td><td className="flex items-center gap-2">{icon(d.device_type)}{d.name}</td><td>{d.device_type.replace('_', ' ')}</td><td>{d.connection_type}</td><td>{d.location || '—'}</td><td><Badge>{d.status}</Badge></td><td>{fmtDate(d.last_seen_at)}</td>
                <td className="text-right">{d.device_type === 'gateway' && can('devices.manage') && <button className="btn-secondary btn-sm" onClick={() => issue(d)}><KeyRound className="h-3.5 w-3.5" />{d.has_token ? 'New token' : 'Get token'}</button>}
                  {can('devices.manage') && <button className="btn-ghost btn-sm text-red-600" onClick={() => setDel(d)}><Trash2 className="h-3.5 w-3.5" /></button>}</td></tr>))}
          </tbody></table></div></div>))}
      <Confirm open={!!del} danger title="Delete device" confirmText="Delete" onCancel={() => setDel(null)} onConfirm={remove} message={<>Delete <b>{del?.name}</b> ({del?.code})? Stored credentials are destroyed. Detection and stock history is kept.</>} />
      <Modal open={!!newDev} onClose={() => setNewDev(null)} size="sm" title="Add scanner or gateway" footer={<button className="btn-primary" disabled={!newDev?.name} onClick={addDev}>Save</button>}>
        {newDev && <div className="space-y-3">
          <Field label="Name"><input className="input" value={newDev.name} onChange={e => setNewDev({ ...newDev, name: e.target.value })} /></Field>
          <Field label="Device type"><select className="input" value={newDev.device_type} onChange={e => setNewDev({ ...newDev, device_type: e.target.value, connection_type: e.target.value === 'gateway' ? 'gateway' : e.target.value === 'bluetooth_scanner' ? 'bluetooth' : 'hid' })}>
            <option value="barcode_scanner">Barcode scanner</option><option value="qr_scanner">QR scanner</option><option value="bluetooth_scanner">Bluetooth handheld scanner</option><option value="gateway">Device Gateway (on-site agent)</option></select></Field>
          <Field label="Location"><input className="input" value={newDev.location} onChange={e => setNewDev({ ...newDev, location: e.target.value })} /></Field>
          <p className="text-xs text-slate-500">{newDev.device_type === 'gateway' ? 'After saving, click “Get token” and follow DEVICE_SETUP.md to install the gateway on a PC in the same network as your cameras.' : 'Pair Bluetooth scanners in the phone/PC Bluetooth settings (HID/keyboard mode). USB scanners need no setup.'}</p>
        </div>}
      </Modal>
      <Modal open={!!token} onClose={() => setToken(null)} size="sm" title="Gateway token">
        <p className="mb-2 text-sm text-slate-600">Copy this token now. It will not be shown again.</p>
        <div className="flex gap-2"><code className="flex-1 break-all rounded bg-slate-100 p-2 text-xs">{token}</code><button className="btn-secondary btn-sm" onClick={() => { navigator.clipboard?.writeText(token || ''); toast.ok('Copied') }}><Copy className="h-3.5 w-3.5" /></button></div>
      </Modal>
    </div>
  )
}

const EMPTY = { name: '', device_type: 'cctv', connection_type: 'rtsp', location: '', ip_address: '', port: '', rtsp_path: '', onvif_port: '', onvif_profile: '', channel: '', username: '', password: '', resolution: '', frame_rate: '', process_fps: 2, status: 'offline', browser_device_id: '', capture_mode: 'monitoring' }

export function CameraForm() {
  const { id } = useParams()
  const isNew = !id || id === 'new'
  const [params] = useSearchParams()
  const nav = useNavigate()
  const toast = useToast()
  const { can } = useAuth()
  const [tab, setTab] = useState<'settings' | 'areas'>(params.get('tab') === 'areas' ? 'areas' : 'settings')
  const [cam, setCam] = useState<any>(null)
  const [f, setF] = useState<any>({ ...EMPTY, ...Object.fromEntries(params.entries()) })
  const [busy, setBusy] = useState(false)
  const [test, setTest] = useState<any>(null)
  const [testing, setTesting] = useState(false)
  const [inputs, setInputs] = useState<MediaDeviceInfo[]>([])
  useEffect(() => {
    if (!isNew) api.get(`/cameras/${id}`).then(c => { setCam(c); setF({ ...EMPTY, ...Object.fromEntries(Object.entries(c).map(([k, v]) => [k, v ?? ''])), password: '', username: '' }) }).catch(e => toast.err(e))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id])
  useEffect(() => { if (f.connection_type === 'browser') listVideoInputs().then(setInputs) }, [f.connection_type])
  const set = (k: string, v: any) => setF({ ...f, [k]: v })
  const body = () => {
    const n = (v: any) => v === '' || v === null ? null : Number(v)
    return { ...f, port: n(f.port), onvif_port: n(f.onvif_port), channel: n(f.channel), frame_rate: n(f.frame_rate), process_fps: Number(f.process_fps) || 2,
      ip_address: f.ip_address || null, rtsp_path: f.rtsp_path || null, location: f.location || null, onvif_profile: f.onvif_profile || null, resolution: f.resolution || null,
      username: f.username === '' ? (isNew ? null : undefined) : f.username, password: f.password || null, browser_device_id: f.browser_device_id || null, status: f.status === 'disabled' ? 'disabled' : 'offline' }
  }
  const save = async () => {
    setBusy(true)
    try {
      const b = body(); if (b.username === undefined) delete (b as any).username
      const r = isNew ? await api.post('/cameras', b) : await api.put(`/cameras/${id}`, b)
      toast.ok('Camera saved'); if (isNew) nav(`/devices/cameras/${r.id}`, { replace: true }); else { setCam(r); set('password', '') }
    } catch (e) { toast.err(e) } finally { setBusy(false) }
  }
  const runTest = async () => {
    setTesting(true); setTest(null)
    try { const b = body(); if (b.username === undefined) delete (b as any).username; setTest(await api.post('/cameras/test', b, isNew ? undefined : { camera_id: id })) } catch (e) { toast.err(e) } finally { setTesting(false) }
  }
  const pull = PULL.includes(f.connection_type)
  const manage = can('devices.manage')
  if (!isNew && !cam) return <PageLoader />
  return (
    <div className="max-w-6xl">
      <PageHeader title={isNew ? 'Add camera' : `${cam.name}`} subtitle={isNew ? 'CCTV / NVR / DVR / IP / Wi-Fi / USB / webcam / phone' : `Camera ID ${cam.code} · ${cam.device_type.toUpperCase()}`} />
      {!isNew && <Tabs value={tab} onChange={setTab} tabs={[{ key: 'settings', label: 'Camera settings' }, { key: 'areas', label: 'Detection areas' }]} />}
      {tab === 'areas' && cam ? <AreaEditor cam={cam} /> : (
        <div className="grid gap-5 lg:grid-cols-5">
          <div className="card space-y-4 p-5 lg:col-span-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Camera ID"><input className="input" disabled value={cam?.code || 'Generated automatically'} /></Field>
              <Field label="Camera name *"><input className="input" value={f.name} onChange={e => set('name', e.target.value)} placeholder="Warehouse gate" /></Field>
              <Field label="Camera type"><select className="input" value={f.device_type} onChange={e => setF({ ...f, device_type: e.target.value, ...(isNew ? { capture_mode: ['webcam', 'usb', 'android', 'iphone'].includes(e.target.value) ? 'scan_station' : 'monitoring' } : {}) })}>{CAM_TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field>
              <Field label="Camera location"><input className="input" value={f.location} onChange={e => set('location', e.target.value)} placeholder="Godown 2, loading bay" /></Field>
              <div className="sm:col-span-2"><Field label="Connection type" hint={CONN.find(c => c[0] === f.connection_type)?.[2]}><select className="input" value={f.connection_type} onChange={e => set('connection_type', e.target.value)}>{CONN.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></Field></div>
            </div>
            {f.connection_type === 'browser' && <Field label="Camera on this computer" hint="Leave on default to choose at capture time."><select className="input" value={f.browser_device_id} onChange={e => set('browser_device_id', e.target.value)}><option value="">Default / choose later</option>{inputs.map((d, i) => <option key={d.deviceId || i} value={d.deviceId}>{d.label || `Camera ${i + 1}`}</option>)}</select></Field>}
            {(pull || f.connection_type === 'gateway') && <>
              <div className="grid gap-3 sm:grid-cols-3">
                <Field label="IP address"><input className="input" value={f.ip_address} onChange={e => set('ip_address', e.target.value)} placeholder="192.168.1.64" /></Field>
                <Field label="Port"><input className="input" type="number" value={f.port} onChange={e => set('port', e.target.value)} placeholder={f.connection_type.startsWith('http') ? '80' : '554'} /></Field>
                <Field label="Channel (NVR/DVR)"><input className="input" type="number" value={f.channel} onChange={e => set('channel', e.target.value)} /></Field>
              </div>
              <Field label={f.connection_type.startsWith('http') ? 'URL path or full URL' : 'RTSP URL / path'} hint="Examples: Hikvision /Streaming/Channels/101 · Dahua /cam/realmonitor?channel=1&subtype=0 · or a full rtsp://ip:554/path. Do not type the password here.">
                <input className="input font-mono" value={f.rtsp_path} onChange={e => set('rtsp_path', e.target.value)} /></Field>
              {f.connection_type === 'onvif' && <div className="grid gap-3 sm:grid-cols-2">
                <Field label="ONVIF port"><input className="input" type="number" value={f.onvif_port} onChange={e => set('onvif_port', e.target.value)} placeholder="80" /></Field>
                <Field label="ONVIF profile token" hint="Optional; first profile is used by default."><input className="input" value={f.onvif_profile} onChange={e => set('onvif_profile', e.target.value)} /></Field></div>}
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Username" hint={cam?.username_set ? 'Saved. Leave blank to keep it.' : undefined}><input className="input" autoComplete="off" value={f.username} onChange={e => set('username', e.target.value)} /></Field>
                <Field label="Password" hint={cam?.has_credentials ? 'Saved securely (encrypted). Leave blank to keep it.' : 'Stored encrypted; never shown again.'}><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={e => set('password', e.target.value)} /></Field>
              </div></>}
            <div className="grid gap-3 sm:grid-cols-4">
              <Field label="Resolution"><select className="input" value={f.resolution} onChange={e => set('resolution', e.target.value)}><option value="">Auto</option>{['640x480', '1280x720', '1920x1080', '2560x1440', '3840x2160'].map(r => <option key={r}>{r}</option>)}</select></Field>
              <Field label="Frame rate"><input className="input" type="number" value={f.frame_rate} onChange={e => set('frame_rate', e.target.value)} placeholder="25" /></Field>
              <Field label="AI frames / sec" hint="0.2–15"><input className="input" type="number" step="0.5" min={0.2} max={15} value={f.process_fps} onChange={e => set('process_fps', e.target.value)} /></Field>
              <Field label="Camera status"><select className="input" value={f.status === 'disabled' ? 'disabled' : 'enabled'} onChange={e => set('status', e.target.value === 'disabled' ? 'disabled' : 'offline')}><option value="enabled">Enabled</option><option value="disabled">Disabled</option></select></Field>
            </div>
            <Field label="How this camera counts stock" hint={f.capture_mode === 'scan_station' ? 'Best for a laptop, USB or phone camera at a counter: hold a product inside the box on screen; it is counted once each time it is shown. Choose Stock In or Stock Out on the camera tile.' : 'Best for CCTV over a doorway, shelf or conveyor: products are counted when they enter a counting zone or cross entry/exit lines (draw them under Detection Areas).'}>
              <select className="input" value={f.capture_mode || 'monitoring'} onChange={e => set('capture_mode', e.target.value)}>
                <option value="scan_station">Scan station: hold product up to the camera</option>
                <option value="monitoring">Monitoring: products moving through zones / lines</option>
              </select></Field>
            {manage && <div className="flex flex-wrap gap-2 border-t border-slate-100 pt-4">
              <button className="btn-secondary" onClick={runTest} disabled={testing || !pull}>{testing ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plug className="h-4 w-4" />}Test connection</button>
              <button className="btn-secondary" onClick={runTest} disabled={testing || !pull}><Camera className="h-4 w-4" />Live preview</button>
              <button className="btn-primary" onClick={save} disabled={busy || !f.name}><Save className="h-4 w-4" />Save camera</button>
              <button className="btn-ghost" onClick={() => { setF(cam ? { ...EMPTY, ...Object.fromEntries(Object.entries(cam).map(([k, v]) => [k, v ?? ''])), password: '', username: '' } : EMPTY); setTest(null) }}><RotateCcw className="h-4 w-4" />Reset</button>
              <button className="btn-ghost" onClick={() => nav('/devices')}><X className="h-4 w-4" />Cancel</button></div>}
          </div>
          <div className="space-y-4 lg:col-span-2">
            <div className="card p-4">
              <h3 className="mb-2 text-sm font-semibold">Connection test & preview</h3>
              {!pull ? <p className="text-sm text-slate-500">{f.connection_type === 'gateway' ? 'This camera is read by the Device Gateway on your local network. Preview appears in Start Capture once monitoring starts.' : 'Browser and phone cameras are previewed in Start Capture on the device that has the camera.'}</p>
                : test ? <div className="space-y-2">
                  <div className={`rounded-lg p-2.5 text-sm ${test.ok ? 'bg-emerald-50 text-emerald-800' : 'bg-red-50 text-red-700'}`}>{test.message}</div>
                  {test.snapshot && <img src={test.snapshot} alt="Live preview" className="w-full rounded-lg" />}
                </div> : <p className="text-sm text-slate-500">Press Test connection to check the camera from the server and see a live frame.</p>}
            </div>
            <div className="card p-4 text-xs text-slate-600">
              <h3 className="mb-1 text-sm font-semibold text-slate-800">Tips</h3>
              <ul className="list-disc space-y-1 pl-4">
                <li>The server must be able to reach the camera's IP. If the cameras are in your shop and the app is in the cloud, use the Device Gateway.</li>
                <li>NVR/DVR: add one camera per channel with the channel's RTSP path.</li>
                <li>Use a sub-stream (e.g. channel 102) to reduce bandwidth; 2 AI frames/sec is enough for counting.</li>
                <li>Credentials are encrypted in the database and never sent back to the browser.</li>
              </ul>
            </div>
          </div>
        </div>)}
    </div>
  )
}

export function Discover() {
  const toast = useToast()
  const nav = useNavigate()
  const [cidr, setCidr] = useState('192.168.1.0/24')
  const [busy, setBusy] = useState<string | null>(null)
  const [found, setFound] = useState<any[]>([])
  const [note, setNote] = useState('')
  const [local, setLocal] = useState<MediaDeviceInfo[] | null>(null)
  const run = async (method: 'onvif' | 'network') => {
    setBusy(method)
    try { const r = await api.post('/devices/discover', { method, cidr }); setFound(r.devices); setNote(r.note); if (!r.devices.length) toast.info('No devices found from the server network') } catch (e) { toast.err(e) } finally { setBusy(null) }
  }
  const browser = async () => {
    try { await navigator.mediaDevices.getUserMedia({ video: true }).then(s => s.getTracks().forEach(t => t.stop())); setLocal(await listVideoInputs()) } catch (e: any) { toast.err(`Camera permission needed: ${e.message || e}`) }
  }
  const register = (d: any) => {
    const q = new URLSearchParams({ name: d.name || '', ip_address: d.ip || '', device_type: d.device_type || 'ip', connection_type: d.connection_type || 'rtsp', ...(d.port ? { port: String(d.port) } : {}) })
    nav(`/devices/cameras/new?${q}`)
  }
  return (
    <div className="max-w-5xl">
      <PageHeader title="Discover Devices" subtitle="Find cameras automatically where the network and browser allow it" />
      <div className="grid gap-4 md:grid-cols-3">
        <div className="card space-y-2 p-4"><h3 className="font-semibold">ONVIF discovery</h3><p className="text-xs text-slate-500">Finds ONVIF cameras/NVRs on the same local network as the server.</p><button className="btn-primary w-full" disabled={!!busy} onClick={() => run('onvif')}>{busy === 'onvif' && <Loader2 className="h-4 w-4 animate-spin" />}Search ONVIF</button></div>
        <div className="card space-y-2 p-4"><h3 className="font-semibold">Network scan</h3><p className="text-xs text-slate-500">Looks for RTSP/NVR ports on a private network range.</p><input className="input" value={cidr} onChange={e => setCidr(e.target.value)} /><button className="btn-primary w-full" disabled={!!busy} onClick={() => run('network')}>{busy === 'network' && <Loader2 className="h-4 w-4 animate-spin" />}Scan network</button></div>
        <div className="card space-y-2 p-4"><h3 className="font-semibold">This device's cameras</h3><p className="text-xs text-slate-500">Webcams, USB cameras and phone cameras visible to this browser.</p><button className="btn-primary w-full" onClick={browser}>Detect cameras</button></div>
      </div>
      {note && <p className="mt-3 text-xs text-slate-500">{note}</p>}
      {found.length > 0 && <div className="card mt-4 overflow-hidden"><table className="tbl"><thead><tr><th>Device</th><th>Type</th><th>Connection</th><th>IP address</th><th>Details</th><th>Status</th><th></th></tr></thead><tbody>
        {found.map((d, i) => d.error ? <tr key={i}><td colSpan={7} className="text-red-600">{d.error}</td></tr> : (
          <tr key={i}><td>{d.name}</td><td>{d.device_type}</td><td>{d.connection_type}</td><td>{d.ip}</td><td className="text-xs">{d.model || (d.services || []).join(', ')}</td><td>{d.registered ? <Badge tone="green">registered</Badge> : <Badge tone="amber">new</Badge>}</td>
            <td>{!d.registered && <button className="btn-primary btn-sm" onClick={() => register(d)}>Register</button>}</td></tr>))}</tbody></table></div>}
      {local && <div className="card mt-4 overflow-hidden"><table className="tbl"><thead><tr><th>Camera on this device</th><th>Type</th><th></th></tr></thead><tbody>
        {local.length === 0 ? <tr><td colSpan={3} className="text-slate-400">No cameras found</td></tr> : local.map((d, i) => (
          <tr key={d.deviceId || i}><td>{d.label || `Camera ${i + 1}`}</td><td>{/usb|uvc/i.test(d.label) ? 'USB camera' : 'Built-in / webcam'}</td>
            <td><button className="btn-primary btn-sm" onClick={() => nav(`/devices/cameras/new?${new URLSearchParams({ name: d.label || 'Webcam', device_type: /usb/i.test(d.label) ? 'usb' : 'webcam', connection_type: 'browser', browser_device_id: d.deviceId })}`)}>Register</button></td></tr>))}</tbody></table></div>}
      <div className="card mt-4 p-4 text-sm text-slate-600">
        <h3 className="mb-1 font-semibold text-slate-800">What can be discovered</h3>
        <ul className="list-disc space-y-1 pl-5 text-xs">
          <li>ONVIF and network scans run on the server. They only see cameras on the server's own network. For cameras at your premises with a cloud server, install the Device Gateway there.</li>
          <li>Browsers can list cameras of the device they run on (after permission), but cannot see network cameras.</li>
          <li>Bluetooth and USB scanners work as keyboards and need no discovery: pair them and scan into Stock Entry. Direct Web Bluetooth scanner integration is pending (see IMPLEMENTATION_STATUS.md).</li>
          <li>Phones: open Start Capture → Mobile Camera on the phone and press “Register this phone”.</li>
        </ul>
      </div>
    </div>
  )
}

export function ConnectionLog() {
  const log = useAsync(() => api.get('/devices/connections'))
  const devs = useAsync(() => api.get('/devices'))
  const name = (id: string) => devs.data?.find((d: any) => d.id === id)
  return (
    <div>
      <PageHeader title="Device Connection Log" subtitle="Latest 200 connection events" />
      {!log.data ? <PageLoader /> : <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th>Time</th><th>Device</th><th>Event</th><th>Message</th></tr></thead><tbody>
        {log.data.length === 0 ? <tr><td colSpan={4} className="py-8 text-center text-slate-400">No events</td></tr> : log.data.map((r: any) => <tr key={r.id}><td>{fmtDate(r.created_at)}</td><td>{name(r.device_id)?.code} {name(r.device_id)?.name}</td><td><Badge tone={r.event.includes('ok') || r.event === 'connected' ? 'green' : r.event === 'disconnected' ? 'gray' : 'red'}>{r.event}</Badge></td><td className="whitespace-normal">{r.message}</td></tr>)}
      </tbody></table></div></div>}
    </div>
  )
}
