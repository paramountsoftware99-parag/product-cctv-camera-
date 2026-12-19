import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDownToLine, ArrowUpFromLine, ScanLine, Search, SlidersHorizontal, Undo2, Camera, Check, X } from 'lucide-react'
import { api, fmtDate, fmtNum } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { useCamera } from '../../lib/camera'
import { Badge, Confirm, Empty, ErrorBox, Field, Modal, PageHeader, PageLoader, Pager, Tabs, useAsync, useToast } from '../../components/ui'

export function CurrentStock() {
  const [q, setQ] = useState(''); const [cat, setCat] = useState(''); const [low, setLow] = useState(false); const [page, setPage] = useState(1)
  const [view, setView] = useState<'product' | 'category' | 'camera'>('product')
  const cats = useAsync(() => api.get('/categories'))
  const bal = useAsync(() => api.get('/stock/balances', { q, category_id: cat, low_only: low, page, page_size: 50 }), [q, cat, low, page])
  const byCat = useAsync(() => api.get('/stock/by-category'))
  const byCam = useAsync(() => api.get('/stock/by-camera'))
  return (
    <div>
      <PageHeader title="Current Stock" subtitle="Balances are calculated from the immutable transaction ledger"
        actions={<Link to="/stock/entry" className="btn-primary"><ArrowDownToLine className="h-4 w-4" />Stock entry</Link>} />
      <Tabs value={view} onChange={setView} tabs={[{ key: 'product', label: 'Product-wise' }, { key: 'category', label: 'Category-wise' }, { key: 'camera', label: 'Camera-wise' }]} />
      {view === 'product' && <>
        <div className="card mb-3 flex flex-wrap gap-3 p-3">
          <div className="relative min-w-[220px] flex-1"><Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input className="input pl-9" placeholder="Search SKU or name" value={q} onChange={e => { setQ(e.target.value); setPage(1) }} /></div>
          <select className="input w-auto" value={cat} onChange={e => { setCat(e.target.value); setPage(1) }}><option value="">All categories</option>{(cats.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={low} onChange={e => { setLow(e.target.checked); setPage(1) }} />Low stock only</label>
        </div>
        {bal.error ? <ErrorBox error={bal.error} /> : !bal.data ? <PageLoader /> : (
          <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th></th><th>SKU</th><th>Product</th><th>Category</th><th className="text-right">Quantity</th><th>Reorder level</th><th></th></tr></thead><tbody>
            {bal.data.items.length === 0 ? <tr><td colSpan={7} className="py-10 text-center text-slate-400">No products</td></tr> : bal.data.items.map((r: any) => (
              <tr key={r.product_id}><td>{r.thumb_url ? <img src={r.thumb_url} className="h-9 w-9 rounded object-cover" alt="" /> : <div className="h-9 w-9 rounded bg-slate-100" />}</td>
                <td className="font-mono text-xs">{r.sku}</td><td><Link className="text-brand-700 hover:underline" to={`/products/${r.product_id}`}>{r.name}</Link></td>
                <td>{r.category || '—'}{r.subcategory ? ` › ${r.subcategory}` : ''}</td><td className="text-right font-semibold">{fmtNum(r.quantity)} {r.unit}</td>
                <td>{fmtNum(r.reorder_level)}</td><td>{r.low && <Badge tone="red">low</Badge>}</td></tr>))}
          </tbody></table></div><div className="px-3"><Pager page={page} pageSize={50} total={bal.data.total} onPage={setPage} /></div></div>)}
      </>}
      {view === 'category' && <div className="card overflow-hidden"><table className="tbl"><thead><tr><th>Category</th><th>Products</th><th className="text-right">Total quantity</th></tr></thead><tbody>
        {(byCat.data || []).map((r: any) => <tr key={r.category}><td>{r.category}</td><td>{r.products}</td><td className="text-right font-semibold">{fmtNum(r.quantity)}</td></tr>)}</tbody></table></div>}
      {view === 'camera' && <div className="card overflow-hidden"><table className="tbl"><thead><tr><th>Camera</th><th>Code</th><th className="text-right">Stock in</th><th className="text-right">Stock out</th><th className="text-right">Transactions</th></tr></thead><tbody>
        {(byCam.data || []).length === 0 ? <tr><td colSpan={5} className="py-8 text-center text-slate-400">No camera-generated stock movements yet</td></tr> :
          byCam.data.map((r: any) => <tr key={r.code}><td>{r.camera}</td><td>{r.code}</td><td className="text-right text-emerald-700">{fmtNum(r.in)}</td><td className="text-right text-red-700">{fmtNum(r.out)}</td><td className="text-right">{r.transactions}</td></tr>)}</tbody></table></div>}
    </div>
  )
}

export function Transactions() {
  const { can } = useAuth()
  const toast = useToast()
  const [f, setF] = useState({ q: '', txn_type: '', source: '', date_from: '', date_to: '' })
  const [page, setPage] = useState(1)
  const [rev, setRev] = useState<any>(null); const [remarks, setRemarks] = useState('')
  const tx = useAsync(() => api.get('/stock/transactions', { ...f, page, page_size: 50 }), [f, page])
  const set = (k: string, v: string) => { setF({ ...f, [k]: v }); setPage(1) }
  const reverse = async () => { try { await api.post(`/stock/transactions/${rev.id}/reverse`, { remarks }); toast.ok('Correction posted'); setRev(null); setRemarks(''); tx.reload() } catch (e) { toast.err(e) } }
  return (
    <div>
      <PageHeader title="Stock Transactions" subtitle="Immutable history. Corrections are posted as new transactions." />
      <div className="card mb-3 grid gap-3 p-3 sm:grid-cols-3 lg:grid-cols-5">
        <input className="input" placeholder="SKU or reference" value={f.q} onChange={e => set('q', e.target.value)} />
        <select className="input" value={f.txn_type} onChange={e => set('txn_type', e.target.value)}><option value="">All types</option><option value="in">Stock in</option><option value="out">Stock out</option><option value="adjustment">Adjustment</option></select>
        <select className="input" value={f.source} onChange={e => set('source', e.target.value)}><option value="">All sources</option>{['manual', 'camera', 'qr', 'barcode', 'correction'].map(s => <option key={s}>{s}</option>)}</select>
        <input className="input" type="date" value={f.date_from} onChange={e => set('date_from', e.target.value)} />
        <input className="input" type="date" value={f.date_to} onChange={e => set('date_to', e.target.value)} />
      </div>
      {tx.error ? <ErrorBox error={tx.error} /> : !tx.data ? <PageLoader /> : (
        <div className="card overflow-hidden"><div className="table-wrap"><table className="tbl"><thead><tr><th>Txn #</th><th>Date & time</th><th>SKU</th><th>Product</th><th>Type</th><th className="text-right">Qty</th><th className="text-right">Previous</th><th className="text-right">New</th><th>Source</th><th>Camera</th><th>User</th><th>Reference</th><th>Remarks</th><th></th></tr></thead><tbody>
          {tx.data.items.length === 0 ? <tr><td colSpan={14} className="py-10 text-center text-slate-400">No transactions</td></tr> : tx.data.items.map((t: any) => (
            <tr key={t.id}><td>{t.number}</td><td>{fmtDate(t.created_at)}</td><td className="font-mono text-xs">{t.sku}</td><td>{t.product_name}</td><td><Badge>{t.txn_type}</Badge></td>
              <td className={`text-right font-medium ${t.quantity < 0 ? 'text-red-600' : 'text-emerald-700'}`}>{t.quantity > 0 ? '+' : ''}{fmtNum(t.quantity)}</td><td className="text-right">{fmtNum(t.previous_stock)}</td><td className="text-right">{fmtNum(t.new_stock)}</td>
              <td>{t.source}</td><td>{t.camera || '—'}</td><td>{t.user || (t.source === 'camera' ? 'AI camera' : '—')}</td><td className="max-w-[160px] truncate" title={t.reference}>{t.reference || ''}</td><td className="max-w-[200px] truncate" title={t.remarks}>{t.remarks || ''}</td>
              <td>{can('stock.adjust') && !t.reverses_id && <button className="btn-ghost btn-sm" title="Post a correcting transaction" onClick={() => setRev(t)}><Undo2 className="h-3.5 w-3.5" />Correct</button>}</td></tr>))}
        </tbody></table></div><div className="px-3"><Pager page={page} pageSize={50} total={tx.data.total} onPage={setPage} /></div></div>)}
      <Confirm open={!!rev} title="Post correction" confirmText="Post correction" onCancel={() => setRev(null)} onConfirm={reverse}
        message={<>This posts an opposite transaction for #{rev?.number} ({rev?.sku}, {fmtNum(rev?.quantity)}). The original stays in the history.</>}>
        <textarea className="input mt-3" rows={2} placeholder="Reason (required)" value={remarks} onChange={e => setRemarks(e.target.value)} />
      </Confirm>
    </div>
  )
}

function ScanBox({ onCode }: { onCode: (code: string, sym: string) => void }) {
  // USB / Bluetooth HID scanners type the code + Enter into the focused field (keyboard wedge).
  const ref = useRef<HTMLInputElement>(null)
  const [v, setV] = useState('')
  const [camOn, setCamOn] = useState(false)
  const cam = useCamera()
  const timer = useRef<number | undefined>(undefined)
  const supported = typeof (window as any).BarcodeDetector !== 'undefined'
  useEffect(() => { ref.current?.focus() }, [])
  useEffect(() => {
    if (!camOn) { cam.stop(); return }
    let stop = false
    cam.start().then(() => {
      const det = new (window as any).BarcodeDetector()
      const loop = async () => {
        if (stop || !cam.videoRef.current) return
        try { const codes = await det.detect(cam.videoRef.current); if (codes[0]) { onCode(codes[0].rawValue, codes[0].format); setCamOn(false); return } } catch { /* frame not ready */ }
        timer.current = window.setTimeout(loop, 250)
      }
      loop()
    })
    return () => { stop = true; clearTimeout(timer.current) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [camOn])
  return (
    <div className="space-y-3">
      <form onSubmit={e => { e.preventDefault(); if (v.trim()) { onCode(v.trim(), 'hid'); setV('') } }} className="flex gap-2">
        <div className="relative flex-1"><ScanLine className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input ref={ref} className="input pl-9 font-mono" placeholder="Scan QR / barcode or type SKU, then Enter" value={v} onChange={e => setV(e.target.value)} /></div>
        <button className="btn-primary">Submit</button>
        <button type="button" className="btn-secondary" onClick={() => setCamOn(!camOn)} disabled={!supported} title={supported ? 'Scan with camera' : 'Camera scanning needs a browser with BarcodeDetector (Chrome/Edge/Android). Use a USB/Bluetooth scanner instead.'}><Camera className="h-4 w-4" /></button>
      </form>
      {camOn && <video ref={cam.videoRef} playsInline muted className="aspect-video w-full rounded-lg bg-black object-contain" />}
      {cam.error && camOn && <p className="text-sm text-amber-700">{cam.error}</p>}
      <p className="text-xs text-slate-500">USB and Bluetooth scanners work as keyboards: pair the scanner with this device, click in the box and scan. {supported ? 'Camera scanning is available on this browser.' : 'Camera scanning is not supported by this browser.'}</p>
    </div>
  )
}

export function StockEntry() {
  const toast = useToast()
  const { can } = useAuth()
  const [tab, setTab] = useState<'scan' | 'manual'>('scan')
  const [scanType, setScanType] = useState<'in' | 'out'>('in')
  const [scanQty, setScanQty] = useState(1)
  const [log, setLog] = useState<any[]>([])
  const [prodQ, setProdQ] = useState('')
  const prods = useAsync(() => api.get('/products', { q: prodQ, page_size: 20 }), [prodQ])
  const [form, setForm] = useState({ product_id: '', txn_type: 'in', quantity: '1', reference: '', remarks: '' })
  const [busy, setBusy] = useState(false)
  const scan = async (code: string, sym: string) => {
    try {
      const r = await api.post('/stock/scan', { code, txn_type: scanType, quantity: scanQty, symbology: sym })
      setLog(l => [{ ok: true, code, ...r.transaction }, ...l].slice(0, 20)); toast.ok(`${r.product.sku}: stock ${scanType === 'in' ? 'in' : 'out'} ${scanQty} → ${r.transaction.new_stock}`)
    } catch (e: any) { setLog(l => [{ ok: false, code, error: e.message }, ...l].slice(0, 20)); toast.err(e) }
  }
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true)
    try {
      const qty = Number(form.quantity)
      const t = await api.post('/stock/transactions', { ...form, quantity: qty, reference: form.reference || null, remarks: form.remarks || null })
      toast.ok(`Posted #${t.number}: ${t.sku} now ${t.new_stock}`); setForm({ ...form, quantity: '1', reference: '', remarks: '' })
    } catch (e) { toast.err(e) } finally { setBusy(false) }
  }
  return (
    <div className="max-w-4xl">
      <PageHeader title="Stock Entry" subtitle="QR / barcode scanning and manual stock in, stock out and adjustments" />
      <Tabs value={tab} onChange={setTab} tabs={[{ key: 'scan', label: 'QR / Barcode scan' }, { key: 'manual', label: 'Manual entry' }]} />
      {tab === 'scan' ? (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="card space-y-4 p-4">
            <div className="flex gap-2">
              <button className={scanType === 'in' ? 'btn-primary flex-1' : 'btn-secondary flex-1'} onClick={() => setScanType('in')}><ArrowDownToLine className="h-4 w-4" />Stock in</button>
              <button className={scanType === 'out' ? 'btn-danger flex-1' : 'btn-secondary flex-1'} onClick={() => setScanType('out')}><ArrowUpFromLine className="h-4 w-4" />Stock out</button>
            </div>
            <Field label="Quantity per scan"><input className="input" type="number" min={0.001} step="any" value={scanQty} onChange={e => setScanQty(Number(e.target.value))} /></Field>
            <ScanBox onCode={scan} />
          </div>
          <div className="card p-4"><h3 className="mb-2 text-sm font-semibold">This session</h3>
            {log.length === 0 ? <p className="text-sm text-slate-400">Scans will appear here</p> : <ul className="divide-y divide-slate-100 text-sm">{log.map((l, i) => (
              <li key={i} className="flex items-center gap-2 py-2">{l.ok ? <Check className="h-4 w-4 text-emerald-600" /> : <X className="h-4 w-4 text-red-600" />}
                <span className="flex-1 truncate">{l.ok ? `${l.sku} ${l.quantity > 0 ? '+' : ''}${l.quantity} → ${l.new_stock}` : `${l.code.slice(0, 30)}: ${l.error}`}</span></li>))}</ul>}
          </div>
        </div>) : (
        <form onSubmit={submit} className="card grid gap-3 p-4 sm:grid-cols-2">
          <Field label="Find product"><input className="input" placeholder="Type SKU or name" value={prodQ} onChange={e => setProdQ(e.target.value)} /></Field>
          <Field label="Product *"><select className="input" required value={form.product_id} onChange={e => setForm({ ...form, product_id: e.target.value })}><option value="">Select…</option>{(prods.data?.items || []).map((p: any) => <option key={p.id} value={p.id}>{p.sku} · {p.name} (stock {p.stock})</option>)}</select></Field>
          <Field label="Transaction type"><select className="input" value={form.txn_type} onChange={e => setForm({ ...form, txn_type: e.target.value })}><option value="in">Stock in</option><option value="out">Stock out</option>{can('stock.adjust') && <option value="adjustment">Adjustment (+/−)</option>}</select></Field>
          <Field label="Quantity *" hint={form.txn_type === 'adjustment' ? 'Use a negative number to reduce stock' : undefined}><input className="input" type="number" step="any" required value={form.quantity} onChange={e => setForm({ ...form, quantity: e.target.value })} /></Field>
          <Field label="Reference"><input className="input" placeholder="Invoice / challan no." value={form.reference} onChange={e => setForm({ ...form, reference: e.target.value })} /></Field>
          <Field label={form.txn_type === 'adjustment' ? 'Remarks *' : 'Remarks'}><input className="input" required={form.txn_type === 'adjustment'} value={form.remarks} onChange={e => setForm({ ...form, remarks: e.target.value })} /></Field>
          <div className="sm:col-span-2"><button className="btn-primary" disabled={busy}><SlidersHorizontal className="h-4 w-4" />Post transaction</button></div>
        </form>)}
    </div>
  )
}

export function Reviews() {
  const toast = useToast()
  const { can } = useAuth()
  const [status, setStatus] = useState<'open' | 'approved' | 'rejected'>('open')
  const r = useAsync(() => api.get('/stock/reviews', { status }), [status])
  const [sel, setSel] = useState<any>(null)
  const [dec, setDec] = useState({ product_id: '', txn_type: 'in', quantity: 1 })
  const prods = useAsync(() => api.get('/products', { page_size: 500 }))
  const open = (x: any) => { setSel(x); setDec({ product_id: x.product?.id || '', txn_type: x.suggested_type || 'in', quantity: x.suggested_quantity || 1 }) }
  const decide = async (approve: boolean) => {
    try { await api.post(`/stock/reviews/${sel.id}`, approve ? { approve, ...dec } : { approve }); toast.ok(approve ? 'Approved and stock updated' : 'Rejected'); setSel(null); r.reload() } catch (e) { toast.err(e) }
  }
  return (
    <div>
      <PageHeader title="Manual Review" subtitle="Detections where the AI was not sure about the product, direction or quantity. Stock changes only after approval." />
      <Tabs value={status} onChange={setStatus} tabs={[{ key: 'open', label: 'Open' }, { key: 'approved', label: 'Approved' }, { key: 'rejected', label: 'Rejected' }]} />
      {r.error ? <ErrorBox error={r.error} /> : !r.data ? <PageLoader /> : r.data.length === 0 ? <Empty title="Nothing to review" /> : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{r.data.map((x: any) => (
          <div key={x.id} className="card overflow-hidden">
            {x.image_url ? <img src={x.image_url} alt="" className="aspect-video w-full bg-slate-100 object-contain" /> : <div className="aspect-video bg-slate-100" />}
            <div className="space-y-1 p-3 text-sm">
              <div className="font-medium">{x.product ? `${x.product.sku} · ${x.product.name}` : 'Unconfirmed product'}</div>
              <div className="text-xs text-slate-500">{x.camera} · {fmtDate(x.created_at)} · confidence {x.confidence !== null ? `${Math.round(x.confidence * 100)}%` : '—'}</div>
              <div className="text-xs text-amber-700">{x.reason}</div>
              {status === 'open' && can('stock.manage') && <button className="btn-primary btn-sm mt-2 w-full" onClick={() => open(x)}>Review</button>}
            </div>
          </div>))}</div>)}
      <Modal open={!!sel} onClose={() => setSel(null)} title="Review detection" footer={<><button className="btn-secondary" onClick={() => decide(false)}>Reject</button><button className="btn-primary" disabled={!dec.product_id} onClick={() => decide(true)}>Approve & update stock</button></>}>
        {sel && <div className="space-y-3">
          {sel.image_url && <img src={sel.image_url} alt="" className="max-h-64 w-full rounded-lg bg-slate-100 object-contain" />}
          <Field label="Product"><select className="input" value={dec.product_id} onChange={e => setDec({ ...dec, product_id: e.target.value })}><option value="">Select…</option>{(prods.data?.items || []).map((p: any) => <option key={p.id} value={p.id}>{p.sku} · {p.name}</option>)}</select></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Movement"><select className="input" value={dec.txn_type} onChange={e => setDec({ ...dec, txn_type: e.target.value })}><option value="in">Stock in</option><option value="out">Stock out</option></select></Field>
            <Field label="Quantity"><input className="input" type="number" min={0.001} step="any" value={dec.quantity} onChange={e => setDec({ ...dec, quantity: Number(e.target.value) })} /></Field>
          </div>
        </div>}
      </Modal>
    </div>
  )
}
