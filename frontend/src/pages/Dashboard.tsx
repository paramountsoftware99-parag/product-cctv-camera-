import { Link } from 'react-router-dom'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Package, Layers, Boxes, ArrowDownToLine, ArrowUpFromLine, Camera, Video, VideoOff, ScanSearch, HelpCircle, Target, Receipt, RefreshCw } from 'lucide-react'
import { api, fmtDate, fmtNum } from '../lib/api'
import { Badge, Empty, ErrorBox, PageHeader, PageLoader, useAsync } from '../components/ui'
import { useEffect } from 'react'

const C = { in: '#10b981', out: '#ef4444', adj: '#8b5cf6', brand: '#2550ea', amber: '#f59e0b' }

function Stat({ label, value, icon, tone, hint, to }: { label: string; value: React.ReactNode; icon: React.ReactNode; tone: string; hint?: string; to?: string }) {
  const body = (
    <div className="card flex items-center gap-3 p-4 transition hover:shadow-md">
      <div className={`rounded-lg p-2.5 ${tone} [&>svg]:h-5 [&>svg]:w-5`}>{icon}</div>
      <div className="min-w-0"><div className="text-xs font-medium leading-tight text-slate-500">{label}</div><div className="text-xl font-semibold text-slate-900">{value}</div>{hint && <div className="truncate text-[11px] text-slate-400" title={hint}>{hint}</div>}</div>
    </div>
  )
  return to ? <Link to={to}>{body}</Link> : body
}

export default function Dashboard() {
  const { data, error, loading, reload } = useAsync(() => api.get('/dashboard'))
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t) }, [reload])
  if (loading && !data) return <PageLoader />
  if (error) return <ErrorBox error={error} onRetry={reload} />
  const d = data!, c = d.cards
  const short = (s: string) => s.slice(5)
  return (
    <div>
      <PageHeader title="Dashboard" subtitle={`Live figures from your records · time zone ${d.timezone}`}
        actions={<button className="btn-secondary" onClick={reload}><RefreshCw className="h-4 w-4" />Refresh</button>} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-4 2xl:grid-cols-6">
        <Stat label="Total Products" value={fmtNum(c.total_products)} icon={<Package />} tone="bg-brand-50 text-brand-600" to="/products" />
        <Stat label="Product Categories" value={fmtNum(c.total_categories)} icon={<Layers />} tone="bg-violet-50 text-violet-600" to="/products/categories" />
        <Stat label="Total Stock Quantity" value={fmtNum(c.total_stock_quantity)} icon={<Boxes />} tone="bg-sky-50 text-sky-600" to="/stock" />
        <Stat label="Today's Stock In" value={fmtNum(c.today_stock_in)} icon={<ArrowDownToLine />} tone="bg-emerald-50 text-emerald-600" />
        <Stat label="Today's Stock Out" value={fmtNum(c.today_stock_out)} icon={<ArrowUpFromLine />} tone="bg-red-50 text-red-600" />
        <Stat label="Today's Transactions" value={fmtNum(c.today_transactions)} icon={<Receipt />} tone="bg-slate-100 text-slate-600" to="/stock/transactions" />
        <Stat label="Connected Cameras" value={fmtNum(c.total_cameras)} icon={<Camera />} tone="bg-brand-50 text-brand-600" to="/devices" />
        <Stat label="Active Cameras" value={fmtNum(c.active_cameras)} icon={<Video />} tone="bg-emerald-50 text-emerald-600" to="/capture" />
        <Stat label="Offline Cameras" value={fmtNum(c.offline_cameras)} icon={<VideoOff />} tone="bg-slate-100 text-slate-500" />
        <Stat label="Identified Objects" value={fmtNum(c.identified_objects)} icon={<ScanSearch />} tone="bg-teal-50 text-teal-600" to="/reports/identification" />
        <Stat label="Unknown Objects" value={fmtNum(c.unknown_objects)} icon={<HelpCircle />} tone="bg-amber-50 text-amber-600" to="/training/unknown" />
        <Stat label="AI Detection Accuracy" value={c.ai_accuracy_pct === null ? '—' : `${c.ai_accuracy_pct}%`} hint={c.ai_accuracy_source} icon={<Target />} tone="bg-fuchsia-50 text-fuchsia-600" to="/reports/ai_accuracy" />
      </div>
      {c.open_reviews > 0 && <Link to="/stock/reviews" className="mt-4 block rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-800">{c.open_reviews} uncertain detection(s) need manual review before stock is updated →</Link>}

      <div className="mt-5 grid gap-4 xl:grid-cols-3">
        <div className="card p-4 xl:col-span-2">
          <h3 className="mb-3 text-sm font-semibold">Stock In / Out (last 14 days)</h3>
          <ResponsiveContainer width="100%" height={260}>
            <AreaChart data={d.stock_flow}>
              <defs>
                <linearGradient id="gIn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={C.in} stopOpacity={0.3} /><stop offset="1" stopColor={C.in} stopOpacity={0} /></linearGradient>
                <linearGradient id="gOut" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={C.out} stopOpacity={0.25} /><stop offset="1" stopColor={C.out} stopOpacity={0} /></linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" /><XAxis dataKey="date" tickFormatter={short} fontSize={11} /><YAxis fontSize={11} allowDecimals={false} />
              <Tooltip /><Legend />
              <Area type="monotone" dataKey="in" name="Stock In" stroke={C.in} fill="url(#gIn)" strokeWidth={2} />
              <Area type="monotone" dataKey="out" name="Stock Out" stroke={C.out} fill="url(#gOut)" strokeWidth={2} />
            </AreaChart>
          </ResponsiveContainer>
        </div>
        <div className="card p-4">
          <h3 className="mb-3 text-sm font-semibold">Live Camera Status</h3>
          {d.cameras.length === 0 ? <Empty title="No cameras yet" action={<Link className="btn-primary" to="/devices/cameras/new">Add camera</Link>} /> : (
            <ul className="divide-y divide-slate-100">
              {d.cameras.map((cam: any) => (
                <li key={cam.id} className="flex items-center gap-3 py-2 text-sm">
                  <span className={`h-2.5 w-2.5 rounded-full ${cam.status === 'online' ? 'bg-emerald-500' : cam.status === 'error' ? 'bg-red-500' : 'bg-slate-300'}`} />
                  <div className="min-w-0 flex-1"><div className="truncate font-medium">{cam.name}</div><div className="text-xs text-slate-500">{cam.code} · {cam.location || 'No location'}</div></div>
                  {cam.monitoring ? <Badge tone="green">monitoring</Badge> : <Badge>{cam.status}</Badge>}
                </li>))}
            </ul>)}
        </div>
        <div className="card p-4">
          <h3 className="mb-3 text-sm font-semibold">Product-wise Stock (top 10)</h3>
          {d.product_stock.length === 0 ? <p className="py-10 text-center text-sm text-slate-400">No stock recorded yet</p> :
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={d.product_stock} layout="vertical" margin={{ left: 10 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" /><XAxis type="number" fontSize={11} /><YAxis type="category" dataKey="sku" width={80} fontSize={11} />
                <Tooltip formatter={(v: any) => fmtNum(v)} labelFormatter={(l: any) => d.product_stock.find((p: any) => p.sku === l)?.name || l} />
                <Bar dataKey="quantity" name="Stock" fill={C.brand} radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>}
        </div>
        <div className="card p-4">
          <h3 className="mb-3 text-sm font-semibold">Camera-wise Detections (14 days)</h3>
          {d.camera_detections.length === 0 ? <p className="py-10 text-center text-sm text-slate-400">No cameras</p> :
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={d.camera_detections}><CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" /><XAxis dataKey="code" fontSize={11} /><YAxis fontSize={11} allowDecimals={false} /><Tooltip /><Bar dataKey="detections" fill="#0ea5e9" radius={[4, 4, 0, 0]} /></BarChart>
            </ResponsiveContainer>}
        </div>
        <div className="card p-4">
          <h3 className="mb-3 text-sm font-semibold">Daily AI Activity</h3>
          <ResponsiveContainer width="100%" height={260}>
            <BarChart data={d.daily_activity}><CartesianGrid strokeDasharray="3 3" stroke="#eef2f7" /><XAxis dataKey="date" tickFormatter={short} fontSize={11} /><YAxis fontSize={11} allowDecimals={false} /><Tooltip /><Legend />
              <Bar dataKey="identified" stackId="a" fill={C.in} name="Identified" /><Bar dataKey="review" stackId="a" fill={C.amber} name="Review" /><Bar dataKey="unknown" stackId="a" fill={C.out} name="Unknown" radius={[4, 4, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <div className="card overflow-hidden xl:col-span-2">
          <div className="flex items-center justify-between p-4 pb-2"><h3 className="text-sm font-semibold">Recent Stock Transactions</h3><Link to="/stock/transactions" className="text-xs text-brand-600">View all</Link></div>
          <div className="table-wrap"><table className="tbl"><thead><tr><th>#</th><th>Time</th><th>Product</th><th>Type</th><th>Qty</th><th>New stock</th><th>Source</th></tr></thead>
            <tbody>{d.recent_transactions.length === 0 ? <tr><td colSpan={7} className="py-8 text-center text-slate-400">No transactions yet</td></tr> :
              d.recent_transactions.map((t: any) => <tr key={t.id}><td>{t.number}</td><td>{fmtDate(t.created_at)}</td><td>{t.sku} · {t.product_name}</td><td><Badge>{t.txn_type}</Badge></td><td>{fmtNum(t.quantity)}</td><td>{fmtNum(t.new_stock)}</td><td>{t.source}{t.camera ? ` · ${t.camera}` : ''}</td></tr>)}</tbody></table></div>
        </div>
        <div className="card p-4">
          <div className="mb-3 flex items-center justify-between"><h3 className="text-sm font-semibold">Recent Unknown Objects</h3><Link to="/training/unknown" className="text-xs text-brand-600">Review</Link></div>
          {d.recent_unknown.length === 0 ? <p className="py-8 text-center text-sm text-slate-400">Nothing to review</p> :
            <div className="grid grid-cols-3 gap-2">{d.recent_unknown.map((u: any) => <Link to="/training/unknown" key={u.id}><img src={u.image_url} alt="Unknown object" className="aspect-square w-full rounded-lg object-cover" /></Link>)}</div>}
        </div>
      </div>
    </div>
  )
}
