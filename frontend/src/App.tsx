import { Navigate, Route, BrowserRouter, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './lib/auth'
import { PageLoader, ToastProvider } from './components/ui'
import Layout from './components/Layout'
import { ForgotPassword, Login, ResetPassword } from './pages/Login'
import Dashboard from './pages/Dashboard'
import Gallery from './pages/products/Gallery'
import ProductDetail from './pages/products/ProductDetail'
import Categories from './pages/products/Categories'
import { CurrentStock, Reviews, StockEntry, Transactions } from './pages/stock/Stock'
import Capture, { MobileCamera } from './pages/capture/Capture'
import { ModelsJobs, ProductTraining, StockRules, TrainingHome, UnknownObjects } from './pages/training/Training'
import { CameraForm, ConnectionLog, DeviceList, Discover } from './pages/devices/Devices'
import { ReportList, ReportView } from './pages/Reports'
import { RolesPage, UsersPage } from './pages/Users'
import { AuditLog, Company, Profile } from './pages/Settings'
import { Companies, PlatformOverview, Technology } from './pages/admin/Platform'

function Guard() {
  const { me, loading } = useAuth()
  if (loading) return <PageLoader />
  if (!me) return <Navigate to="/login" replace />
  return <Layout />
}

function Home() {
  const { me } = useAuth()
  return me?.tenant ? <Dashboard /> : <Navigate to="/platform" replace />
}

function PublicOnly({ children }: { children: React.ReactNode }) {
  const { me, loading } = useAuth()
  if (loading) return <PageLoader />
  return me ? <Navigate to="/" replace /> : <>{children}</>
}

export default function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<PublicOnly><Login /></PublicOnly>} />
            <Route path="/forgot-password" element={<ForgotPassword />} />
            <Route path="/reset-password" element={<ResetPassword />} />
            <Route element={<Guard />}>
              <Route index element={<Home />} />
              <Route path="capture" element={<Capture />} />
              <Route path="capture/mobile" element={<MobileCamera />} />
              <Route path="products" element={<Gallery />} />
              <Route path="products/categories" element={<Categories />} />
              <Route path="products/:id" element={<ProductDetail />} />
              <Route path="stock" element={<CurrentStock />} />
              <Route path="stock/entry" element={<StockEntry />} />
              <Route path="stock/transactions" element={<Transactions />} />
              <Route path="stock/reviews" element={<Reviews />} />
              <Route path="training" element={<TrainingHome />} />
              <Route path="training/products" element={<ProductTraining />} />
              <Route path="training/rules" element={<StockRules />} />
              <Route path="training/unknown" element={<UnknownObjects />} />
              <Route path="training/models" element={<ModelsJobs />} />
              <Route path="reports" element={<ReportList />} />
              <Route path="reports/:kind" element={<ReportView />} />
              <Route path="devices" element={<DeviceList />} />
              <Route path="devices/cameras/new" element={<CameraForm />} />
              <Route path="devices/cameras/:id" element={<CameraForm />} />
              <Route path="devices/discover" element={<Discover />} />
              <Route path="devices/log" element={<ConnectionLog />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="users/roles" element={<RolesPage />} />
              <Route path="settings/profile" element={<Profile />} />
              <Route path="settings/company" element={<Company />} />
              <Route path="settings/audit" element={<AuditLog />} />
              <Route path="platform" element={<PlatformOverview />} />
              <Route path="platform/companies" element={<Companies />} />
              <Route path="platform/technology" element={<Technology />} />
              <Route path="platform/audit" element={<AuditLog platform />} />
              <Route path="*" element={<div className="py-20 text-center text-slate-500">Page not found</div>} />
            </Route>
          </Routes>
        </AuthProvider>
      </ToastProvider>
    </BrowserRouter>
  )
}
