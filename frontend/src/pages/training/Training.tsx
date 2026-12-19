import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Boxes, BrainCircuit, CheckCircle2, Info, Save, Upload, Trash2, Download, EyeOff, Link2, PackagePlus } from 'lucide-react'
import { api, download, fmtDate } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { Badge, Confirm, Empty, ErrorBox, Field, Modal, PageHeader, PageLoader, Pager, Tabs, useAsync, useToast } from '../../components/ui'
import Gallery from '../products/Gallery'

function ModelCard() {
  const s = useAsync(() => api.get('/ai/status'))
  useEffect(() => { const t = setInterval(s.reload, 5000); return () => clearInterval(t) }, [s.reload])
  if (!s.data) return null
  const d = s.data
  if (!d.provider) return <ErrorBox error={d.error} />
  const caps = d.provider.capabilities
  return (
    <div className="card mb-4 grid gap-4 p-4 md:grid-cols-4">
      <div><div className="text-xs text-slate-500">AI provider</div><div className="font-semibold">{d.provider.name}</div><div className="text-xs text-slate-500">Training: {caps.custom_training?.replace('_', ' ')} · {caps.runs_offline ? 'runs offline' : 'cloud'}</div></div>
      <div><div className="text-xs text-slate-500">Active model version</div><div className="font-semibold">{d.model ? `v${d.model.version}` : 'Not trained yet'}</div>{d.model && <div className="text-xs text-slate-500">{d.model.product_count} products · {d.model.image_count} images · {fmtDate(d.model.created_at)}</div>}</div>
      <div><div className="text-xs text-slate-500">Identification accuracy</div><div className="font-semibold">{d.reviewed_accuracy !== null ? `${Math.round(d.reviewed_accuracy * 100)}% (operator-reviewed)` : d.model?.metrics?.loo_accuracy != null ? `${Math.round(d.model.metrics.loo_accuracy * 100)}% (validation)` : '—'}</div>
        <div className="text-xs text-slate-500">Validation tests each reference image against the others</div></div>
      <div className="flex flex-wrap content-start gap-1.5">{Object.entries(d.products_by_status).map(([k, v]: any) => <Badge key={k}>{`${k}: ${v}`}</Badge>)}</div>
      <p className="flex gap-2 text-xs text-slate-500 md:col-span-4"><Info className="h-4 w-4 shrink-0" />Adding images does not teach the AI by itself. Each training run builds a new model version from all reference images; products show “completed” once included. {caps.notes}</p>
    </div>
  )
}

export function TrainingHome() {
  return (
    <div>
      <PageHeader title="AI Chatbot Training" subtitle="Teach the system your products and how stock should be counted" />
      <ModelCard />
      <div className="grid gap-4 md:grid-cols-2">
        <Link to="/training/products" className="card flex gap-4 p-6 hover:border-brand-400">
          <div className="h-fit rounded-xl bg-brand-50 p-3"><BrainCircuit className="h-8 w-8 text-brand-600" /></div>
          <div><h3 className="text-lg font-semibold">Product / Object Training</h3><p className="mt-1 text-sm text-slate-500">Create new objects, add reference images, retrain products and check training status, model version and accuracy.</p></div>
        </Link>
        <Link to="/training/rules" className="card flex gap-4 p-6 hover:border-brand-400">
          <div className="h-fit rounded-xl bg-emerald-50 p-3"><Boxes className="h-8 w-8 text-emerald-600" /></div>
          <div><h3 className="text-lg font-semibold">Stock Calculation</h3><p className="mt-1 text-sm text-slate-500">Configure stock in/out rules, direction, counting, duplicate prevention, confidence thresholds and camera-wise rules.</p></div>
        </Link>
      </div>
    </div>
  )
}

export function ProductTraining() {
  return <div><ModelCard /><Gallery title="Product / Object Training" trainingView /></div>
}

const RULES: { key: string; label: string; type: 'number' | 'select' | 'bool'; options?: [string, string][]; hint: string; step?: number }[] = [
  { key: 'count_mode', label: 'Counting method', type: 'select', options: [['zone_entry', 'Object appears in counting zone'], ['line_crossing', 'Object crosses entry/exit line']], hint: 'Line crossing gives direction automatically. Draw lines in Device Management → camera → Detection areas.' },
  { key: 'default_movement', label: 'Stock movement (zone mode)', type: 'select', options: [['in', 'Stock In'], ['out', 'Stock Out'], ['review', 'Ask for manual review']], hint: 'What a detection in the counting zone means for this camera.' },
  { key: 'confidence_threshold', label: 'Confidence threshold', type: 'number', step: 0.05, hint: 'At or above this, stock is updated automatically (0–1).' },
  { key: 'review_threshold', label: 'Review threshold', type: 'number', step: 0.05, hint: 'Between this and the confidence threshold, detections go to manual review. Below it: unknown object.' },
  { key: 'min_detection_seconds', label: 'Minimum detection duration (s)', type: 'number', step: 0.5, hint: 'An object must be tracked at least this long before it counts.' },
  { key: 'min_frames', label: 'Minimum frames', type: 'number', step: 1, hint: 'Processed frames an object must appear in before counting.' },
  { key: 'cooldown_seconds', label: 'Duplicate cooldown (s)', type: 'number', step: 1, hint: 'The same product on the same camera and direction is not counted again within this time.' },
  { key: 'quantity_per_detection', label: 'Quantity per detection', type: 'number', step: 1, hint: 'Use e.g. 10 when a box of 10 is identified as one object.' },
  { key: 'track_max_age_seconds', label: 'Tracking memory (s)', type: 'number', step: 0.5, hint: 'How long an object can disappear before it is treated as a new object.' },
  { key: 'unknown_min_frames', label: 'Unknown object min frames', type: 'number', step: 1, hint: 'Unrecognised objects are saved only if seen this many frames.' },
  { key: 'qr_in_frames', label: 'Read product QR codes in video', type: 'bool', hint: 'Identify products by their printed QR label when visible.' },
  { key: 'allow_negative_stock', label: 'Allow negative stock', type: 'bool', hint: 'If off, a stock-out larger than available goes to review.' },
  { key: 'low_stock_alerts', label: 'Low-stock email alerts', type: 'bool', hint: 'Email company admins when a product falls to its reorder level (set on the product page).' },
]

function RuleForm({ values, onChange, partial }: { values: any; onChange: (v: any) => void; partial?: boolean }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      {RULES.map(r => (
        <Field key={r.key} label={r.label} hint={r.hint}>
          {r.type === 'select' ? <select className="input" value={values[r.key] ?? ''} onChange={e => onChange({ ...values, [r.key]: e.target.value || null })}>{partial && <option value="">Use company default</option>}{r.options!.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            : r.type === 'bool' ? <select className="input" value={values[r.key] === undefined || values[r.key] === null ? '' : String(values[r.key])} onChange={e => onChange({ ...values, [r.key]: e.target.value === '' ? null : e.target.value === 'true' })}>{partial && <option value="">Use company default</option>}<option value="true">Yes</option><option value="false">No</option></select>
              : <input className="input" type="number" min={0} step={r.step} placeholder={partial ? 'Company default' : ''} value={values[r.key] ?? ''} onChange={e => onChange({ ...values, [r.key]: e.target.value === '' ? null : Number(e.target.value) })} />}
        </Field>))}
    </div>
  )
}

export function StockRules() {
  const toast = useToast()
  const { can } = useAuth()
  const { data, error, reload } = useAsync(() => api.get('/ai/stock-rules'))
  const [vals, setVals] = useState<any>(null)
  const [camSel, setCamSel] = useState<any>(null)
  const [camVals, setCamVals] = useState<any>({})
  useEffect(() => { if (data) setVals(data.rules) }, [data])
  if (error) return <ErrorBox error={error} />
  if (!vals) return <PageLoader />
  const save = async () => { try { const clean = Object.fromEntries(Object.entries(vals).filter(([, v]) => v !== null)); setVals(await api.put('/ai/stock-rules', clean)); toast.ok('Stock calculation rules saved. Cameras pick them up within seconds.') } catch (e) { toast.err(e) } }
  const saveCam = async () => { try { await api.put(`/cameras/${camSel.id}/rules`, camVals); toast.ok('Camera rules saved'); setCamSel(null); reload() } catch (e) { toast.err(e) } }
  return (
    <div className="max-w-5xl">
      <PageHeader title="Stock Calculation Training" subtitle="Rules that turn AI detections into stock movements without double counting" actions={can('training.manage') && <button className="btn-primary" onClick={save}><Save className="h-4 w-4" />Save company rules</button>} />
      <div className="card p-5"><RuleForm values={vals} onChange={setVals} /></div>
      <h2 className="mb-2 mt-6 font-semibold">Camera-wise rules</h2>
      <p className="mb-3 text-sm text-slate-500">Override any rule for a single camera, e.g. the inward gate counts Stock In and the dispatch gate counts Stock Out. Detection areas (zones and lines) are drawn per camera in Device Management.</p>
      <div className="card overflow-hidden"><table className="tbl"><thead><tr><th>Camera</th><th>Overrides</th><th></th></tr></thead><tbody>
        {data.cameras.length === 0 ? <tr><td colSpan={3} className="py-6 text-center text-slate-400">No cameras</td></tr> : data.cameras.map((c: any) => (
          <tr key={c.id}><td>{c.name} <span className="text-xs text-slate-500">{c.code}</span></td><td className="whitespace-normal text-xs">{Object.keys(c.rules || {}).length ? Object.entries(c.rules).map(([k, v]) => `${k}: ${v}`).join(' · ') : 'Uses company rules'}</td>
            <td className="text-right">{can('training.manage') && <button className="btn-secondary btn-sm" onClick={() => { setCamSel(c); setCamVals(c.rules || {}) }}>Edit</button>} <Link className="btn-ghost btn-sm" to={`/devices/cameras/${c.id}?tab=areas`}>Areas</Link></td></tr>))}
      </tbody></table></div>
      <Modal open={!!camSel} onClose={() => setCamSel(null)} size="lg" title={`Rules for ${camSel?.name}`} footer={<><button className="btn-secondary" onClick={() => setCamVals({})}>Clear overrides</button><button className="btn-primary" onClick={saveCam}>Save</button></>}>
        <RuleForm values={camVals} onChange={setCamVals} partial />
      </Modal>
    </div>
  )
}

export function UnknownObjects() {
  const toast = useToast()
  const { can } = useAuth()
  const [status, setStatus] = useState('new'); const [page, setPage] = useState(1)
  const u = useAsync(() => api.get('/ai/unknown-objects', { status, page, page_size: 60 }), [status, page])
  const prods = useAsync(() => api.get('/products', { page_size: 500 }))
  const cats = useAsync(() => api.get('/categories'))
  const [sel, setSel] = useState<any>(null)
  const [mode, setMode] = useState<'assign' | 'create'>('assign')
  const [assign, setAssign] = useState({ product_id: '', retrain: true })
  const [np, setNp] = useState({ sku: '', name: '', category_id: '', colour: '', retrain: true })
  const [del, setDel] = useState<any>(null)
  const done = (m: string) => { toast.ok(m); setSel(null); u.reload() }
  const doAssign = async () => { try { await api.post(`/ai/unknown-objects/${sel.id}/assign`, { product_id: assign.product_id, add_as_reference: true, retrain: assign.retrain }); done('Assigned. The image was added as a reference image.') } catch (e) { toast.err(e) } }
  const doCreate = async () => { try { await api.post(`/ai/unknown-objects/${sel.id}/create-product`, { ...np, category_id: np.category_id || null, colour: np.colour || null }); done(np.retrain ? 'New product created and training queued' : 'New product created') } catch (e) { toast.err(e) } }
  const ignore = async (x: any) => { try { await api.post(`/ai/unknown-objects/${x.id}/ignore`); done('Ignored') } catch (e) { toast.err(e) } }
  const remove = async () => { try { await api.del(`/ai/unknown-objects/${del.id}`); setDel(null); done('Deleted') } catch (e) { toast.err(e) } }
  return (
    <div>
      <PageHeader title="Unknown Objects" subtitle="Objects the AI saw but could not confidently match. They never change stock until you decide." />
      <Tabs value={status} onChange={s => { setStatus(s); setPage(1) }} tabs={[{ key: 'new', label: 'To review' }, { key: 'assigned', label: 'Assigned' }, { key: 'trained', label: 'Trained' }, { key: 'ignored', label: 'Ignored' }, { key: 'all', label: 'All' }]} />
      {u.error ? <ErrorBox error={u.error} /> : !u.data ? <PageLoader /> : u.data.items.length === 0 ? <Empty title="No unknown objects" text="When monitoring sees something it cannot identify, it appears here." /> : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">{u.data.items.map((x: any) => (
            <div key={x.id} className="card overflow-hidden">
              <img src={x.image_url} alt="Unknown object" className="aspect-square w-full bg-slate-100 object-cover" />
              <div className="space-y-1 p-2.5 text-xs">
                <div className="flex justify-between"><span>{x.camera_code || '—'}</span><Badge>{x.status}</Badge></div>
                <div className="text-slate-500">{fmtDate(x.created_at)}</div>
                <div className="text-slate-500">{x.location || ''} · conf {Math.round(x.confidence * 100)}%</div>
                {x.best_guess && <div className="truncate text-slate-500" title={x.best_guess.name}>Closest: {x.best_guess.sku}</div>}
                {x.assigned && <div className="truncate text-emerald-700">→ {x.assigned.sku}</div>}
                {can('training.manage') && x.status === 'new' && <div className="flex gap-1 pt-1">
                  <button className="btn-primary btn-sm flex-1" onClick={() => { setSel(x); setMode('assign'); setAssign({ product_id: x.best_guess?.id || '', retrain: true }) }}>Review</button>
                  <button className="btn-secondary btn-sm" title="Ignore" onClick={() => ignore(x)}><EyeOff className="h-3.5 w-3.5" /></button>
                  <button className="btn-secondary btn-sm text-red-600" title="Delete" onClick={() => setDel(x)}><Trash2 className="h-3.5 w-3.5" /></button></div>}
              </div>
            </div>))}</div>
          <Pager page={page} pageSize={60} total={u.data.total} onPage={setPage} />
        </>)}
      <Modal open={!!sel} onClose={() => setSel(null)} size="lg" title="Review unknown object"
        footer={mode === 'assign' ? <button className="btn-primary" disabled={!assign.product_id} onClick={doAssign}><Link2 className="h-4 w-4" />Assign to product</button>
          : <button className="btn-primary" disabled={!np.sku || !np.name} onClick={doCreate}><PackagePlus className="h-4 w-4" />Create product</button>}>
        {sel && <div className="grid gap-4 sm:grid-cols-2">
          <div><img src={sel.image_url} alt="" className="w-full rounded-lg bg-slate-100" /><dl className="mt-2 grid grid-cols-2 gap-1 text-xs"><dt className="text-slate-500">Camera</dt><dd>{sel.camera} ({sel.camera_code})</dd><dt className="text-slate-500">Location</dt><dd>{sel.location || '—'}</dd><dt className="text-slate-500">Date & time</dt><dd>{fmtDate(sel.created_at)}</dd><dt className="text-slate-500">Confidence</dt><dd>{Math.round(sel.confidence * 100)}%</dd></dl></div>
          <div>
            <Tabs value={mode} onChange={setMode} tabs={[{ key: 'assign', label: 'Assign existing product' }, { key: 'create', label: 'Create / train new product' }]} />
            {mode === 'assign' ? <div className="space-y-3">
              <Field label="Product"><select className="input" value={assign.product_id} onChange={e => setAssign({ ...assign, product_id: e.target.value })}><option value="">Select…</option>{(prods.data?.items || []).map((p: any) => <option key={p.id} value={p.id}>{p.sku} · {p.name}</option>)}</select></Field>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={assign.retrain} onChange={e => setAssign({ ...assign, retrain: e.target.checked })} />Add image as reference and retrain</label>
              <p className="text-xs text-slate-500">Approving does not post stock. Use Manual Review or Stock Entry if this object should change stock.</p>
            </div> : <div className="space-y-3">
              <Field label="SKU *"><input className="input" value={np.sku} onChange={e => setNp({ ...np, sku: e.target.value })} /></Field>
              <Field label="Name *"><input className="input" value={np.name} onChange={e => setNp({ ...np, name: e.target.value })} /></Field>
              <Field label="Category"><select className="input" value={np.category_id} onChange={e => setNp({ ...np, category_id: e.target.value })}><option value="">—</option>{(cats.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></Field>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={np.retrain} onChange={e => setNp({ ...np, retrain: e.target.checked })} />Train as new product now</label>
            </div>}
          </div>
        </div>}
      </Modal>
      <Confirm open={!!del} danger title="Delete unknown object" confirmText="Delete" onCancel={() => setDel(null)} onConfirm={remove} message="Delete this unknown object record and its review status?" />
    </div>
  )
}

export function ModelsJobs() {
  const toast = useToast()
  const { can } = useAuth()
  const models = useAsync(() => api.get('/ai/models'))
  const jobs = useAsync(() => api.get('/ai/jobs'))
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<any>(null)
  useEffect(() => { const t = setInterval(() => { jobs.reload(); models.reload() }, 4000); return () => clearInterval(t) }, [jobs.reload, models.reload])
  const activate = async (id: string) => { try { toast.ok((await api.post(`/ai/models/${id}/activate`)).message); models.reload() } catch (e) { toast.err(e) } }
  const retry = async (id: string) => { try { await api.post(`/ai/jobs/${id}/retry`); toast.ok('Retry queued'); jobs.reload() } catch (e) { toast.err(e) } }
  const test = async () => { if (!file) return; const fd = new FormData(); fd.append('file', file); try { setResult(await api.post('/ai/identify', fd)) } catch (e) { toast.err(e) } }
  return (
    <div>
      <PageHeader title="Models & Training Jobs" subtitle="Every training run creates a new model version. You can switch back to any earlier version." />
      <div className="grid gap-5 xl:grid-cols-3">
        <div className="space-y-5 xl:col-span-2">
          <div className="card overflow-hidden"><div className="border-b border-slate-100 px-4 py-3 text-sm font-semibold">Training jobs</div><div className="table-wrap"><table className="tbl"><thead><tr><th>Requested</th><th>Product</th><th>Provider</th><th>Status</th><th>Model</th><th>Result / error</th><th></th></tr></thead><tbody>
            {(jobs.data || []).length === 0 ? <tr><td colSpan={7} className="py-6 text-center text-slate-400">No training yet</td></tr> : jobs.data.map((j: any) => (
              <tr key={j.id}><td>{fmtDate(j.created_at)}</td><td>{j.product ? j.product.sku : 'All products'}</td><td>{j.provider_key}</td><td><Badge>{j.status}</Badge></td><td>{j.model_version ? `v${j.model_version}` : '—'}</td>
                <td className="max-w-xs truncate" title={j.error || JSON.stringify(j.metrics)}>{j.error ? <span className="text-red-600">{j.error}</span> : j.metrics?.loo_accuracy != null ? `validation ${Math.round(j.metrics.loo_accuracy * 100)}%` : ''}</td>
                <td>{j.status === 'failed' && can('training.manage') && <button className="btn-secondary btn-sm" onClick={() => retry(j.id)}>Retry</button>}</td></tr>))}
          </tbody></table></div></div>
          <div className="card overflow-hidden"><div className="border-b border-slate-100 px-4 py-3 text-sm font-semibold">Model versions</div><div className="table-wrap"><table className="tbl"><thead><tr><th>Version</th><th>Provider</th><th>Created</th><th>Products</th><th>Images</th><th>Validation</th><th></th></tr></thead><tbody>
            {(models.data || []).map((m: any) => (
              <tr key={m.id}><td className="font-semibold">v{m.version}</td><td>{m.provider_key}</td><td>{fmtDate(m.created_at)}</td><td>{m.product_count}</td><td>{m.image_count}</td><td>{m.metrics?.loo_accuracy != null ? `${Math.round(m.metrics.loo_accuracy * 100)}%` : '—'}</td>
                <td>{m.is_active ? <Badge tone="green">active</Badge> : can('training.manage') && <button className="btn-secondary btn-sm" onClick={() => activate(m.id)}>Activate</button>}</td></tr>))}
          </tbody></table></div></div>
        </div>
        <div className="card h-fit space-y-3 p-4">
          <h3 className="text-sm font-semibold">Test identification</h3>
          <p className="text-xs text-slate-500">Upload a photo to see what the active model recognises.</p>
          <label className="flex cursor-pointer items-center gap-2 rounded-lg border-2 border-dashed border-slate-300 p-4 text-sm hover:border-brand-400"><Upload className="h-4 w-4" />{file ? file.name : 'Choose photo'}<input type="file" accept="image/*" className="hidden" onChange={e => { setFile(e.target.files?.[0] || null); setResult(null) }} /></label>
          {file && <img src={URL.createObjectURL(file)} alt="" className="max-h-48 w-full rounded-lg object-contain" />}
          <button className="btn-primary w-full" disabled={!file} onClick={test}>Identify</button>
          {result && <div className="rounded-lg bg-slate-50 p-3 text-sm">
            <div className="flex items-center gap-2">{result.status === 'identified' && <CheckCircle2 className="h-4 w-4 text-emerald-600" />}<Badge>{result.status}</Badge><span>{Math.round(result.confidence * 100)}% confidence</span></div>
            {result.product && <div className="mt-1 font-semibold">{result.product.sku} · {result.product.name}</div>}
            <div className="mt-2 text-xs text-slate-500">Candidates: {result.candidates.map((c: any) => `${c.sku} (${Math.round(c.score * 100)}%)`).join(', ') || 'none'}</div>
          </div>}
        </div>
        {can('training.manage') && <CloudDatasetExport />}
      </div>
    </div>
  )
}

function CloudDatasetExport() {
  const toast = useToast()
  const [f, setF] = useState({ target: 'google_vision', bucket: '', prefix: 'stocksense-dataset', product_set_id: 'stocksense' })
  const [busy, setBusy] = useState(false)
  const go = async () => {
    setBusy(true)
    try { await download('/ai/datasets/export', f, `stocksense-${f.target}-dataset.zip`); toast.ok('Dataset downloaded. Follow README.txt inside the zip.') } catch (e) { toast.err(e) } finally { setBusy(false) }
  }
  const scheme = f.target === 'google_vision' ? 'gs' : 's3'
  return (
    <div className="card h-fit space-y-3 p-4 xl:col-span-3">
      <h3 className="text-sm font-semibold">Export training images for a cloud AI provider</h3>
      <p className="text-xs text-slate-500">Google Vision Product Search and AWS Rekognition Custom Labels train inside your own cloud account. This creates a zip with every reference image, sorted by SKU, plus the import file that service expects and step-by-step instructions.</p>
      <div className="grid gap-3 md:grid-cols-4">
        <Field label="Provider"><select className="input" value={f.target} onChange={e => setF({ ...f, target: e.target.value })}><option value="google_vision">Google Cloud Vision</option><option value="aws_rekognition">AWS Rekognition</option></select></Field>
        <Field label={`Bucket you will upload to (${scheme}://)`}><input className="input" placeholder="my-company-images" value={f.bucket} onChange={e => setF({ ...f, bucket: e.target.value })} /></Field>
        <Field label="Folder in bucket"><input className="input" value={f.prefix} onChange={e => setF({ ...f, prefix: e.target.value })} /></Field>
        {f.target === 'google_vision' && <Field label="Product set ID"><input className="input" value={f.product_set_id} onChange={e => setF({ ...f, product_set_id: e.target.value })} /></Field>}
      </div>
      <button className="btn-primary" disabled={!f.bucket || busy} onClick={go}><Download className="h-4 w-4" />{busy ? 'Preparing…' : 'Download dataset'}</button>
    </div>
  )
}
