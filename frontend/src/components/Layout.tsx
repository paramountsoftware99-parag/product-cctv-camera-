import { useEffect, useState, type ReactNode } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import clsx from 'clsx'
import {
  LayoutDashboard, Camera, Package, Boxes, BrainCircuit, FileBarChart, Cpu, Users, Settings, ChevronDown, Menu, X,
  LogOut, Building2, SlidersHorizontal, ScanLine,
} from 'lucide-react'
import { useAuth } from '../lib/auth'

type Item = { label: string; to?: string; icon?: ReactNode; perm?: string; children?: Item[]; super?: boolean; tenant?: boolean }

const MENU: Item[] = [
  { label: 'Dashboard', to: '/', icon: <LayoutDashboard />, perm: 'dashboard.view', tenant: true },
  { label: 'Start Capture', icon: <Camera />, perm: 'capture.view', tenant: true, children: [
    { label: 'Live Monitoring', to: '/capture' }, { label: 'Mobile Camera', to: '/capture/mobile' },
    { label: 'Manual Review', to: '/stock/reviews' }] },
  { label: 'Product Management', icon: <Package />, perm: 'products.view', tenant: true, children: [
    { label: 'Product Gallery', to: '/products' }, { label: 'Train Object', to: '/products?train=1', perm: 'products.manage' },
    { label: 'Categories', to: '/products/categories' }] },
  { label: 'Stock Management', icon: <Boxes />, perm: 'stock.view', tenant: true, children: [
    { label: 'Current Stock', to: '/stock' }, { label: 'Stock Entry & Scan', to: '/stock/entry', perm: 'stock.manage' },
    { label: 'Transactions', to: '/stock/transactions' }, { label: 'Pending Reviews', to: '/stock/reviews' }] },
  { label: 'AI Chatbot Training', icon: <BrainCircuit />, perm: 'training.view', tenant: true, children: [
    { label: 'Overview', to: '/training' }, { label: 'Product / Object Training', to: '/training/products' },
    { label: 'Stock Calculation', to: '/training/rules' }, { label: 'Unknown Objects', to: '/training/unknown' },
    { label: 'Models & Jobs', to: '/training/models' }] },
  { label: 'Reports', to: '/reports', icon: <FileBarChart />, perm: 'reports.view', tenant: true },
  { label: 'Device Management', icon: <Cpu />, perm: 'devices.view', tenant: true, children: [
    { label: 'All Devices', to: '/devices' }, { label: 'Add Camera', to: '/devices/cameras/new', perm: 'devices.manage' },
    { label: 'Discover Devices', to: '/devices/discover', perm: 'devices.manage' }, { label: 'Connection Log', to: '/devices/log' }] },
  { label: 'User Management', icon: <Users />, perm: 'users.view', tenant: true, children: [
    { label: 'Users', to: '/users' }, { label: 'Roles & Permissions', to: '/users/roles' }] },
  { label: 'Super Admin', icon: <Building2 />, super: true, children: [
    { label: 'Platform Overview', to: '/platform' }, { label: 'Companies', to: '/platform/companies' },
    { label: 'Technology Configuration', to: '/platform/technology' }, { label: 'Platform Audit Log', to: '/platform/audit' }] },
  { label: 'Settings', icon: <Settings />, children: [
    { label: 'My Profile', to: '/settings/profile' }, { label: 'Company Profile', to: '/settings/company', perm: 'settings.view', tenant: true },
    { label: 'Audit Log', to: '/settings/audit', perm: 'settings.view', tenant: true }] },
]

function useVisible() {
  const { me, can } = useAuth()
  const ok = (i: Item) => (!i.super || me?.is_super_admin) && (!i.tenant || !!me?.tenant) && (!i.perm || can(i.perm))
  return MENU.filter(ok).map(i => ({ ...i, children: i.children?.filter(ok) }))
}

function NavTree({ onNavigate }: { onNavigate: () => void }) {
  const items = useVisible()
  const loc = useLocation()
  const activeGroup = items.find(i => i.children?.some(c => c.to && loc.pathname.startsWith(c.to.split('?')[0]) && c.to !== '/'))?.label
  const [open, setOpen] = useState<Record<string, boolean>>({})
  useEffect(() => { if (activeGroup) setOpen(o => ({ ...o, [activeGroup]: true })) }, [activeGroup])
  return (
    <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-3">
      {items.map(i => i.children ? (
        <div key={i.label}>
          <button onClick={() => setOpen(o => ({ ...o, [i.label]: !o[i.label] }))}
            className={clsx('flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium', activeGroup === i.label ? 'text-white' : 'text-slate-300 hover:bg-white/5 hover:text-white')}>
            <span className="[&>svg]:h-[18px] [&>svg]:w-[18px]">{i.icon}</span><span className="flex-1 text-left">{i.label}</span>
            <ChevronDown className={clsx('h-4 w-4 transition', open[i.label] && 'rotate-180')} />
          </button>
          {open[i.label] && (
            <div className="ml-[22px] mt-0.5 space-y-0.5 border-l border-white/10 pl-3">
              {i.children.map(c => (
                <NavLink key={c.to} to={c.to!} end onClick={onNavigate}
                  className={({ isActive }) => clsx('block rounded-md px-3 py-1.5 text-[13px]', isActive && !c.to!.includes('?') ? 'bg-brand-600 text-white' : 'text-slate-400 hover:bg-white/5 hover:text-white')}>{c.label}</NavLink>
              ))}
            </div>
          )}
        </div>
      ) : (
        <NavLink key={i.label} to={i.to!} end onClick={onNavigate}
          className={({ isActive }) => clsx('flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium [&>svg]:h-[18px] [&>svg]:w-[18px]', isActive ? 'bg-brand-600 text-white' : 'text-slate-300 hover:bg-white/5 hover:text-white')}>
          {i.icon}{i.label}
        </NavLink>
      ))}
    </nav>
  )
}

export default function Layout() {
  const { me, logout } = useAuth()
  const [mobileOpen, setMobileOpen] = useState(false)
  const nav = useNavigate()
  const side = (
    <div className="flex h-full flex-col bg-ink-900">
      <div className="flex items-center gap-2.5 px-5 py-4">
        <div className="rounded-lg bg-brand-600 p-1.5"><ScanLine className="h-5 w-5 text-white" /></div>
        <div><div className="text-[15px] font-semibold text-white">StockSense AI</div><div className="text-[11px] text-slate-400">Smart Stock Management</div></div>
      </div>
      <NavTree onNavigate={() => setMobileOpen(false)} />
      <div className="border-t border-white/10 p-3 text-xs text-slate-400">
        <div className="truncate font-medium text-slate-200">{me?.full_name}</div>
        <div className="truncate">{me?.tenant?.name || 'Platform administrator'}</div>
      </div>
    </div>
  )
  return (
    <div className="min-h-screen lg:pl-64">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 lg:block no-print">{side}</aside>
      {mobileOpen && <div className="fixed inset-0 z-40 lg:hidden no-print"><div className="absolute inset-0 bg-slate-900/60" onClick={() => setMobileOpen(false)} /><div className="absolute inset-y-0 left-0 w-72">{side}</div></div>}
      <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur no-print">
        <button className="btn-ghost p-1.5 lg:hidden" aria-label="Open menu" onClick={() => setMobileOpen(true)}>{mobileOpen ? <X /> : <Menu />}</button>
        <div className="flex-1 truncate text-sm font-medium text-slate-600">{me?.tenant?.name || 'Super Admin Console'}</div>
        <span className="badge bg-slate-100 text-slate-600 hidden sm:inline-flex">{me?.role.replace('_', ' ')}</span>
        <button className="btn-ghost btn-sm" onClick={() => nav('/settings/profile')}><SlidersHorizontal className="h-4 w-4" /><span className="hidden sm:inline">{me?.username}</span></button>
        <button className="btn-ghost btn-sm" onClick={logout}><LogOut className="h-4 w-4" /><span className="hidden sm:inline">Sign out</span></button>
      </header>
      <main className="mx-auto max-w-[1600px] p-4 sm:p-6 print-full"><Outlet /></main>
    </div>
  )
}
