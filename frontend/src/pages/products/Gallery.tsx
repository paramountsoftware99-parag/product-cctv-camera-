import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { Eye, Pencil, Plus, Search, Trash2, ImageOff, Sparkles } from 'lucide-react'
import { api } from '../../lib/api'
import { useAuth } from '../../lib/auth'
import { Badge, Confirm, Empty, ErrorBox, PageHeader, PageLoader, Pager, useAsync, useToast } from '../../components/ui'
import TrainObject from './TrainObject'

export default function Gallery({ title = 'Product Gallery', trainingView = false }: { title?: string; trainingView?: boolean }) {
  const { can } = useAuth()
  const toast = useToast()
  const nav = useNavigate()
  const [params, setParams] = useSearchParams()
  const [q, setQ] = useState(''); const [cat, setCat] = useState(''); const [sub, setSub] = useState(''); const [page, setPage] = useState(1)
  const [status, setStatus] = useState('')
  const [debounced, setDebounced] = useState('')
  const [del, setDel] = useState<any>(null); const [busy, setBusy] = useState(false)
  useEffect(() => { const t = setTimeout(() => { setDebounced(q); setPage(1) }, 300); return () => clearTimeout(t) }, [q])
  const cats = useAsync(() => api.get('/categories'))
  const prods = useAsync(() => api.get('/products', { page, page_size: 120, q: debounced, category_id: cat, subcategory_id: sub, training_status: status }), [page, debounced, cat, sub, status])
  const trainOpen = params.get('train') === '1'
  const setTrain = (v: boolean) => { if (v) params.set('train', '1'); else params.delete('train'); setParams(params, { replace: true }) }
  const subs = (cats.data || []).find((c: any) => c.id === cat)?.subcategories || []
  const filtered = !!(debounced || cat || sub || status)
  const remove = async () => {
    setBusy(true)
    try { await api.del(`/products/${del.id}`); toast.ok('Product deleted. Stock history was kept.'); setDel(null); prods.reload() } catch (e) { toast.err(e) } finally { setBusy(false) }
  }
  const trainAll = async () => { try { await api.post('/ai/train', {}); toast.ok('Training queued for all products') } catch (e) { toast.err(e) } }
  return (
    <div>
      <PageHeader title={title} subtitle={prods.data ? `${prods.data.total.toLocaleString()} products` : undefined}
        actions={<>
          {trainingView && can('training.manage') && <button className="btn-secondary" onClick={trainAll}><Sparkles className="h-4 w-4" />Retrain all</button>}
          {can('products.manage') && <button className="btn-primary" onClick={() => setTrain(true)}><Plus className="h-4 w-4" />{trainingView ? 'Create New Object' : 'Train Object'}</button>}
        </>} />
      <div className="card mb-4 grid gap-3 p-3 sm:grid-cols-2 lg:grid-cols-4">
        <div className="relative"><Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" /><input className="input pl-9" placeholder="Search name, SKU, colour" value={q} onChange={e => setQ(e.target.value)} /></div>
        <select className="input" value={cat} onChange={e => { setCat(e.target.value); setSub(''); setPage(1) }}><option value="">All categories</option>{(cats.data || []).map((c: any) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        <select className="input" value={sub} onChange={e => { setSub(e.target.value); setPage(1) }} disabled={!subs.length}><option value="">All subcategories</option>{subs.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
        <select className="input" value={status} onChange={e => { setStatus(e.target.value); setPage(1) }}><option value="">Any training status</option>{['untrained', 'pending', 'processing', 'completed', 'failed'].map(s => <option key={s}>{s}</option>)}</select>
      </div>
      {prods.error ? <ErrorBox error={prods.error} onRetry={prods.reload} /> : prods.loading && !prods.data ? <PageLoader /> :
        prods.data.items.length === 0 ? (filtered ? <Empty title="No products match your filters" /> :
          <Empty title="Your product gallery is empty" text="Create the gallery by training your first object: capture photos with a camera or upload images, then give it a SKU and name."
            action={can('products.manage') && <button className="btn-primary px-6 py-3 text-base" onClick={() => setTrain(true)}><Plus className="h-5 w-5" />Create Gallery</button>} />) : (
          <>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
              {prods.data.items.map((p: any) => (
                <div key={p.id} className="card group flex flex-col overflow-hidden">
                  <Link to={`/products/${p.id}`} className="relative aspect-[4/3] bg-slate-100">
                    {p.thumb_url ? <img src={p.thumb_url} alt={p.name} loading="lazy" className="h-full w-full object-cover" /> : <div className="grid h-full place-items-center text-slate-300"><ImageOff className="h-10 w-10" /></div>}
                    <span className="absolute left-2 top-2"><Badge>{p.training_status}</Badge></span>
                    <span className="absolute right-2 top-2 rounded bg-black/60 px-1.5 py-0.5 text-[11px] text-white">{p.image_count} img</span>
                  </Link>
                  <div className="flex flex-1 flex-col p-3">
                    <div className="text-xs font-mono text-slate-500">{p.sku}</div>
                    <div className="truncate font-medium" title={p.name}>{p.name}</div>
                    <div className="truncate text-xs text-slate-500">{p.category || 'Uncategorised'}{p.subcategory ? ` › ${p.subcategory}` : ''} · Stock {p.stock}</div>
                    <div className="mt-3 flex gap-1.5">
                      <button className="btn-secondary btn-sm flex-1" onClick={() => nav(`/products/${p.id}`)}><Eye className="h-3.5 w-3.5" />Details</button>
                      {can('products.manage') && <button className="btn-secondary btn-sm" aria-label="Edit" onClick={() => nav(`/products/${p.id}?edit=1`)}><Pencil className="h-3.5 w-3.5" /></button>}
                      {can('products.manage') && <button className="btn-secondary btn-sm text-red-600" aria-label="Delete" onClick={() => setDel(p)}><Trash2 className="h-3.5 w-3.5" /></button>}
                    </div>
                  </div>
                </div>))}
            </div>
            <Pager page={page} pageSize={120} total={prods.data.total} onPage={setPage} />
          </>)}
      <TrainObject open={trainOpen} onClose={() => setTrain(false)} onSaved={() => prods.reload()} />
      <Confirm open={!!del} danger title="Delete product" busy={busy} confirmText="Delete" onCancel={() => setDel(null)} onConfirm={remove}
        message={<>Delete <b>{del?.sku} · {del?.name}</b>? It will be removed from the gallery and from AI identification. Its stock transactions and identification history are kept.</>} />
    </div>
  )
}
