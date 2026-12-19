import { useEffect, useRef, useState } from 'react'
import { Lock, Unlock, Trash2, Eye, EyeOff, Square, Pentagon, Minus, Save, RefreshCw } from 'lucide-react'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { Badge, Confirm, useToast } from '../../components/ui'

const TYPES = [
  ['counting_zone', 'Counting zone', '#10b981'], ['ignore_zone', 'Ignore zone', '#64748b'],
  ['entry_line', 'Entry line (stock in)', '#2550ea'], ['exit_line', 'Exit line (stock out)', '#ef4444'],
] as const
const color = (t: string) => TYPES.find(x => x[0] === t)?.[2] || '#000'

// Draw rectangles, polygons and lines over the camera picture. Coordinates are stored 0..1.
export default function AreaEditor({ cam }: { cam: any }) {
  const toast = useToast()
  const { can } = useAuth()
  const manage = can('devices.manage')
  const [areas, setAreas] = useState<any[]>([])
  const [tool, setTool] = useState<'rectangle' | 'polygon' | 'line'>('rectangle')
  const [atype, setAtype] = useState('counting_zone')
  const [draft, setDraft] = useState<number[][]>([])
  const [hover, setHover] = useState<number[] | null>(null)
  const [name, setName] = useState('')
  const [direction, setDirection] = useState('any')
  const [snap, setSnap] = useState(Date.now())
  const [del, setDel] = useState<any>(null)
  const ref = useRef<SVGSVGElement>(null)
  const load = () => api.get(`/cameras/${cam.id}/areas`).then(setAreas).catch(e => toast.err(e))
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { load() }, [cam.id])
  useEffect(() => { if (atype.endsWith('line')) setTool('line'); else if (tool === 'line') setTool('rectangle') }, [atype]) // eslint-disable-line
  const pt = (e: React.MouseEvent) => { const r = ref.current!.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))].map(v => Math.round(v * 1000) / 1000) }
  const click = (e: React.MouseEvent) => {
    if (!manage) return
    const p = pt(e)
    if (tool === 'polygon') { setDraft(d => [...d, p]); return }
    if (draft.length === 0) setDraft([p]); else { setDraft([draft[0], p]) }
  }
  const finishable = (tool === 'polygon' && draft.length >= 3) || (tool !== 'polygon' && draft.length === 2)
  const save = async () => {
    try {
      await api.post(`/cameras/${cam.id}/areas`, { name: name || TYPES.find(t => t[0] === atype)![1], area_type: atype, shape: tool, points: draft, direction: atype.endsWith('line') ? direction : null })
      setDraft([]); setName(''); load(); toast.ok('Area saved')
    } catch (e) { toast.err(e) }
  }
  const update = async (a: any, patch: any) => { try { await api.put(`/cameras/${cam.id}/areas/${a.id}`, { ...a, ...patch }); load() } catch (e) { toast.err(e) } }
  const remove = async () => { try { await api.del(`/cameras/${cam.id}/areas/${del.id}`); setDel(null); load() } catch (e) { toast.err(e); setDel(null) } }
  const poly = (pts: number[][], shape: string) => shape === 'rectangle' && pts.length === 2 ? [[pts[0][0], pts[0][1]], [pts[1][0], pts[0][1]], [pts[1][0], pts[1][1]], [pts[0][0], pts[1][1]]] : pts
  const P = (pts: number[][]) => pts.map(p => `${p[0] * 1000},${p[1] * 562.5}`).join(' ')
  const preview = draft.length && hover ? (tool === 'polygon' ? [...draft, hover] : [draft[0], hover]) : draft
  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <div className="xl:col-span-2">
        <div className="relative aspect-video select-none overflow-hidden rounded-lg bg-slate-900">
          <img src={`/api/v1/cameras/${cam.id}/snapshot?t=${snap}`} alt="" className="absolute inset-0 h-full w-full object-contain" onError={e => ((e.target as HTMLImageElement).style.display = 'none')} />
          <svg ref={ref} viewBox="0 0 1000 562.5" className="absolute inset-0 h-full w-full cursor-crosshair" onClick={click} onMouseMove={e => draft.length && setHover(pt(e))} onDoubleClick={() => finishable && save()}>
            {areas.map(a => {
              const c = color(a.area_type)
              return a.shape === 'line' ? <g key={a.id} opacity={a.is_enabled ? 1 : 0.35}><polyline points={P(a.points)} stroke={c} strokeWidth={5} fill="none" strokeDasharray={a.is_locked ? '' : '14 6'} /><text x={a.points[0][0] * 1000 + 6} y={a.points[0][1] * 562.5 + 22} fill={c} fontSize={22} fontWeight={700}>{a.name}</text></g>
                : <g key={a.id} opacity={a.is_enabled ? 1 : 0.35}><polygon points={P(poly(a.points, a.shape))} fill={c} fillOpacity={0.18} stroke={c} strokeWidth={3} /><text x={poly(a.points, a.shape)[0][0] * 1000 + 6} y={poly(a.points, a.shape)[0][1] * 562.5 + 24} fill={c} fontSize={22} fontWeight={700}>{a.name}</text></g>
            })}
            {preview.length > 0 && (tool === 'line' ? <polyline points={P(preview)} stroke={color(atype)} strokeWidth={5} fill="none" />
              : <polygon points={P(poly(preview, tool))} fill={color(atype)} fillOpacity={0.25} stroke={color(atype)} strokeWidth={3} strokeDasharray="8 4" />)}
            {draft.map((p, i) => <circle key={i} cx={p[0] * 1000} cy={p[1] * 562.5} r={7} fill="#fff" stroke={color(atype)} strokeWidth={3} />)}
          </svg>
        </div>
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
          <button className="btn-ghost btn-sm" onClick={() => setSnap(Date.now())}><RefreshCw className="h-3.5 w-3.5" />Refresh picture</button>
          {tool === 'polygon' ? 'Click to add corners; double-click or Save to finish.' : 'Click two points.'} Lines: an object crossing the entry line counts as stock in; the exit line as stock out.
        </div>
      </div>
      <div className="space-y-4">
        {manage && <div className="card space-y-3 p-4">
          <h3 className="text-sm font-semibold">Draw new area</h3>
          <select className="input" value={atype} onChange={e => { setAtype(e.target.value); setDraft([]) }}>{TYPES.map(t => <option key={t[0]} value={t[0]}>{t[1]}</option>)}</select>
          {!atype.endsWith('line') && <div className="flex gap-2">
            <button className={tool === 'rectangle' ? 'btn-primary btn-sm flex-1' : 'btn-secondary btn-sm flex-1'} onClick={() => { setTool('rectangle'); setDraft([]) }}><Square className="h-3.5 w-3.5" />Rectangle</button>
            <button className={tool === 'polygon' ? 'btn-primary btn-sm flex-1' : 'btn-secondary btn-sm flex-1'} onClick={() => { setTool('polygon'); setDraft([]) }}><Pentagon className="h-3.5 w-3.5" />Polygon</button></div>}
          {atype.endsWith('line') && <select className="input" value={direction} onChange={e => setDirection(e.target.value)}><option value="any">Count crossings in either direction</option><option value="positive">Only one direction (A→B side)</option><option value="negative">Only the opposite direction</option></select>}
          <input className="input" placeholder="Name (optional)" value={name} onChange={e => setName(e.target.value)} />
          <div className="flex gap-2"><button className="btn-primary btn-sm flex-1" disabled={!finishable} onClick={save}><Save className="h-3.5 w-3.5" />Save area</button><button className="btn-secondary btn-sm" onClick={() => setDraft([])}>Clear</button></div>
        </div>}
        <div className="card divide-y divide-slate-100">
          <h3 className="px-4 py-3 text-sm font-semibold">Areas on this camera ({areas.length})</h3>
          {areas.length === 0 && <p className="px-4 py-3 text-sm text-slate-500">No areas. The whole picture is used and no direction is known.</p>}
          {areas.map(a => (
            <div key={a.id} className="flex items-center gap-2 px-4 py-2 text-sm">
              <span className="h-3 w-3 rounded-sm" style={{ background: color(a.area_type) }} />
              <div className="min-w-0 flex-1"><div className="truncate">{a.name}</div><div className="text-xs text-slate-500">{a.area_type.replace('_', ' ')} · {a.shape}{a.direction ? ` · ${a.direction}` : ''}</div></div>
              {!a.is_enabled && <Badge>disabled</Badge>}
              {manage && <>
                <button className="btn-ghost p-1" title={a.is_enabled ? 'Disable' : 'Enable'} onClick={() => update(a, { is_enabled: !a.is_enabled })}>{a.is_enabled ? <Eye className="h-4 w-4" /> : <EyeOff className="h-4 w-4" />}</button>
                <button className="btn-ghost p-1" title={a.is_locked ? 'Unlock' : 'Lock'} onClick={() => update(a, { is_locked: !a.is_locked })}>{a.is_locked ? <Lock className="h-4 w-4 text-amber-600" /> : <Unlock className="h-4 w-4" />}</button>
                <button className="btn-ghost p-1 text-red-600" title="Delete" disabled={a.is_locked} onClick={() => setDel(a)}><Trash2 className="h-4 w-4" /></button></>}
            </div>))}
        </div>
        <p className="flex items-start gap-1.5 text-xs text-slate-500"><Minus className="mt-0.5 h-3 w-3" />Only objects inside counting zones are counted; objects in ignore zones are skipped. Choose the counting method in AI Training → Stock Calculation.</p>
      </div>
      <Confirm open={!!del} danger title="Delete area" confirmText="Delete" onCancel={() => setDel(null)} onConfirm={remove} message={<>Delete <b>{del?.name}</b>?</>} />
    </div>
  )
}
