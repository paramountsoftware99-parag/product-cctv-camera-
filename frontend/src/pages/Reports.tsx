import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowDown, ArrowUp, FileSpreadsheet, FileText, Printer, Search, FileBarChart } from 'lucide-react'
import { api, download, fmtDate, fmtNum } from '../lib/api'
import { useAuth } from '../lib/auth'
import { ErrorBox, PageHeader, PageLoader, Pager, useAsync, useToast } from '../components/ui'

const DESC: Record<string, string> = {
  identification: 'Every AI identification with confidence, camera and movement', stock_in: 'All stock-in transactions', stock_out: 'All stock-out transactions',
  current_stock: 'Current quantity per product', unknown_objects: 'Objects the AI could not match', camera_wise: 'Detections and stock movements per camera',
  date_wise: 'Daily totals', time_wise: 'Totals by hour of day', user_activity: 'Everything users did (audit log)', ai_accuracy: 'Identification quality per day and model',
  device_connection: 'Camera and device connection events', stock_adjustment: 'Adjustments and corrections',
}
const FILTERS: Record<string, string[]> = {
  identification: ['date', 'product', 'camera', 'status'], stock_in: ['date', 'product', 'camera', 'user'], stock_out: ['date', 'product', 'camera', 'user'],
  current_stock: ['product'], unknown_objects: ['date', 'camera', 'status'], camera_wise: ['date', 'camera'], date_wise: ['date', 'product', 'camera', 'user', 'type'],
  time_wise: ['date', 'product', 'camera', 'user', 'type'], user_activity: ['date', 'user'], ai_accuracy: ['date', 'camera'], device_connection: ['date', 'status'], stock_adjustment: ['date', 'product', 'user'],
}
const STATUS: Record<string, string[]> = { identification: ['identified', 'review', 'unknown'], unknown_objects: ['new', 'assigned', 'trained', 'ignored'], device_connection: ['connected', 'disconnected', 'test_ok', 'test_failed', 'error'] }

export function ReportList() {
  const r = useAsync(() => api.get('/reports'))
  if (!r.data) return <PageLoader />
  return (
    <div>
      <PageHeader title="Reports" subtitle="Filter, search, sort, export to Excel/PDF and print" />
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {r.data.map((x: any, i: number) => (
          <Link key={x.key} to={`/reports/${x.key}`} className="card flex gap-3 p-4 hover:border-brand-400">
            <div className="h-fit rounded-lg bg-brand-50 p-2 text-brand-600"><FileBarChart className="h-5 w-5" /></div>
            <div><div className="text-xs text-slate-400">{i + 1}</div><div className="font-semibold">{x.title}</div><div className="text-xs text-slate-500">{DESC[x.key]}</div></div>
          </Link>))}
      </div>
    </div>
  )
}

const fmt = (k: string, v: any) => {
  if (v === null || v === undefined || v === '') return '—'
  if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(v)) return fmtDate(v)
  if (k === 'image' && typeof v === 'string') return <img src={`/api/v1/files/${v}`} alt="" className="h-10 w-10 rounded object-cover" />
  if (typeof v === 'number') return fmtNum(v, 2)
  return String(v)
}

export function ReportView() {
  const { kind } = useParams()
  const { can } = useAuth()
  const toast = useToast()
  const fl = FILTERS[kind!] || []
  const [f, setF] = useState<any>({ date_from: '', date_to: '', sku: '', category_id: '', subcategory_id: '', camera_id: '', user_id: '', txn_type: '', status: '' })
  const [q, setQ] = useState(''); const [qd, setQd] = useState('')
  const [sort, setSort] = useState<string | undefined>(); const [desc, setDesc] = useState(true); const [page, setPage] = useState(1); const [size, setSize] = useState(50)
  useEffect(() => { const t = setTimeout(() => { setQd(q); setPage(1) }, 350); return () => clearTimeout(t) }, [q])
  const params = { ...f, q: qd, sort, desc, page, page_size: size }
  const r = useAsync(() => api.get(`/reports/${kind}`, params), [kind, JSON.stringify(params)])
  const cats = useAsync(() => fl.includes('product') ? api.get('/categories') : Promise.resolve([]), [kind])
  const cams = useAsync(() => fl.includes('camera') ? api.get('/cameras') : Promise.resolve([]), [kind])
  const users = useAsync(() => fl.includes('user') && can('users.view') ? api.get('/users') : Promise.resolve([]), [kind])
  const set = (k: string, v: string) => { setF({ ...f, [k]: v }); setPage(1) }
  const exp = async (format: 'xlsx' | 'pdf') => { try { await download(`/reports/${kind}/export`, { ...f, q: qd, sort, desc, format }, `${kind}.${format}`) } catch (e) { toast.err(e) } }
  const subs = (cats.data || []).find((c: any) => c.id === f.category_id)?.subcategories || []
  return (
    <div>
      <PageHeader title={r.data?.title || 'Report'} subtitle={DESC[kind!]}
        actions={<>{can('reports.export') && <><button className="btn-secondary" onClick={() => exp('xlsx')}><FileSpreadsheet className="h-4 w-4" />Excel</button><button className="btn-secondary" onClick={() => exp('pdf')}><FileText className="h-4 w-4" />PDF</button></>}
          <button className="btn-secondary" onClick={() => window.print()}><Printer className="h-4 w-4" />Print</button></>} />
      <div className="card mb-3 grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-6 no-print">
        <div className="relative"><Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input className="input pl-9" placeholder="Search…" value={q} onChange={e => setQ(e.target.value)} /></div>
        {fl.includes('date') && <><input className="input" type="date" title="From date" value={f.date_from} onChange={e => set('date_from', e.target.value)} /><input className="input" type="date" title="To date" value={f.date_to} onChange={e => set('date_to', e.target.value)} /></>}
        {fl.includes('product') && <><input className="input" placeholder="SKU" value={f.sku} onChange={e => set('sku', e.target.value)} />
          <select className="input" value={f.category_id} onChange={e => { setF({ ...f, category_id: e.target.value, subcategory_id: '' }); setPage(1) }}><option value="">All categories</option>{(cats.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <select className="input" value={f.subcategory_id} disabled={!subs.length} onChange={e => set('subcategory_id', e.target.value)}><option value="">All subcategories</option>{subs.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></>}
        {fl.includes('camera') && <select className="input" value={f.camera_id} onChange={e => set('camera_id', e.target.value)}><option value="">All cameras</option>{(cams.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.code} · {c.name}</option>)}</select>}
        {fl.includes('user') && <select className="input" value={f.user_id} onChange={e => set('user_id', e.target.value)}><option value="">All users</option>{(users.data || []).map((u: any) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select>}
        {fl.includes('type') && <select className="input" value={f.txn_type} onChange={e => set('txn_type', e.target.value)}><option value="">All transaction types</option><option value="in">Stock in</option><option value="out">Stock out</option><option value="adjustment">Adjustment</option></select>}
        {fl.includes('status') && <select className="input" value={f.status} onChange={e => set('status', e.target.value)}><option value="">All statuses</option>{(STATUS[kind!] || []).map(s => <option key={s}>{s}</option>)}</select>}
      </div>
      {r.error ? <ErrorBox error={r.error} /> : !r.data ? <PageLoader /> : (
        <div className="card overflow-hidden">
          <div className="table-wrap"><table className="tbl"><thead><tr>{r.data.columns.map((c: string) => (
            <th key={c} className="cursor-pointer select-none" onClick={() => { if (sort === c) setDesc(!desc); else { setSort(c); setDesc(true) } }}>
              <span className="inline-flex items-center gap-1">{c.replace(/_/g, ' ')}{sort === c && (desc ? <ArrowDown className="h-3 w-3" /> : <ArrowUp className="h-3 w-3" />)}</span></th>))}</tr></thead>
            <tbody>{r.data.rows.length === 0 ? <tr><td colSpan={r.data.columns.length} className="py-10 text-center text-slate-400">No records for these filters</td></tr> :
              r.data.rows.map((row: any, i: number) => <tr key={i}>{r.data.columns.map((c: string) => <td key={c}>{fmt(c, row[c])}</td>)}</tr>)}</tbody></table></div>
          <div className="flex items-center gap-3 px-3"><select className="input w-auto no-print" value={size} onChange={e => { setSize(Number(e.target.value)); setPage(1) }}>{[25, 50, 100, 250, 500].map(n => <option key={n} value={n}>{n} / page</option>)}</select><div className="flex-1"><Pager page={page} pageSize={size} total={r.data.total} onPage={setPage} /></div></div>
        </div>)}
    </div>
  )
}
