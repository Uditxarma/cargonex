import { Navigate, Route, Routes } from 'react-router-dom'
import { ChangePasswordPage } from './auth/ChangePasswordPage'
import { LoginPage } from './auth/LoginPage'
import { RequireRole } from './auth/RequireRole'
import { AppShell } from './components/AppShell'
import { CarrierPayPage } from './pages/accounting/CarrierPayPage'
import { DriverPayPage } from './pages/accounting/DriverPayPage'
import { ReceivablesPage } from './pages/accounting/ReceivablesPage'
import { DashboardPage } from './pages/dashboard/DashboardPage'
import { ListPage } from './pages/lists/ListPage'
import { BoardPage } from './pages/loads/BoardPage'
import { LoadDetailPage } from './pages/loads/LoadDetailPage'
import { LoadFormPage } from './pages/loads/LoadFormPage'
import { SearchPage } from './pages/loads/SearchPage'
import { AuditLogPage } from './pages/settings/AuditLogPage'
import { CompanyPage } from './pages/settings/CompanyPage'
import { SettingsLayout } from './pages/settings/SettingsLayout'
import { UsersPage } from './pages/settings/UsersPage'

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/change-password" element={<ChangePasswordPage />} />
      <Route element={<RequireRole />}>
        <Route element={<AppShell />}>
          <Route index element={<Navigate to="/dashboard" replace />} />
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/board" element={<BoardPage />} />
          <Route path="/loads" element={<SearchPage />} />
          <Route path="/loads/:id" element={<LoadDetailPage />} />
          <Route element={<RequireRole roles={['admin', 'dispatcher']} />}>
            <Route path="/loads/new" element={<LoadFormPage />} />
            <Route path="/loads/:id/edit" element={<LoadFormPage />} />
          </Route>
          <Route path="/lists/:list" element={<ListPage />} />
          <Route element={<RequireRole roles={['admin', 'accounting']} />}>
            <Route
              path="/accounting/receivables"
              element={<ReceivablesPage />}
            />
            <Route path="/accounting/driver-pay" element={<DriverPayPage />} />
            <Route
              path="/accounting/carrier-pay"
              element={<CarrierPayPage />}
            />
          </Route>
          <Route element={<RequireRole roles={['admin']} />}>
            <Route path="/settings" element={<SettingsLayout />}>
              <Route index element={<CompanyPage />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="audit" element={<AuditLogPage />} />
            </Route>
          </Route>
          <Route
            path="*"
            element={<p className="text-sm text-slate-500">Page not found.</p>}
          />
        </Route>
      </Route>
    </Routes>
  )
}
