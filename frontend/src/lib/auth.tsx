import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, setUnauthorizedHandler } from './api'

export type Me = {
  id: string; email: string; username: string; full_name: string; phone?: string
  is_super_admin: boolean; is_company_admin: boolean; role: string
  tenant: { id: string; name: string; slug: string } | null
  permissions: string[]; roles: string[]
}

type Ctx = { me: Me | null; loading: boolean; can: (p: string) => boolean; refresh: () => Promise<void>; logout: () => Promise<void>; setMe: (m: Me | null) => void }
const AuthCtx = createContext<Ctx>(null as unknown as Ctx)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null)
  const [loading, setLoading] = useState(true)
  const refresh = useCallback(async () => {
    try { setMe(await api.get<Me>('/auth/me')) } catch { setMe(null) } finally { setLoading(false) }
  }, [])
  useEffect(() => { setUnauthorizedHandler(() => setMe(null)); refresh() }, [refresh])
  const logout = async () => { try { await api.post('/auth/logout') } finally { setMe(null) } }
  const can = (p: string) => !!me && (me.is_super_admin || me.permissions.includes(p))
  return <AuthCtx.Provider value={{ me, loading, can, refresh, logout, setMe }}>{children}</AuthCtx.Provider>
}

export const useAuth = () => useContext(AuthCtx)
