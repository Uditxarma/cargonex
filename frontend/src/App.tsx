import { Navigate, Route, Routes } from 'react-router-dom'
import { ChangePasswordPage } from './auth/ChangePasswordPage'
import { LoginPage } from './auth/LoginPage'
import { RequireRole } from './auth/RequireRole'
import { useAccess } from './auth/useMe'
import { AppShell } from './components/AppShell'
import { HOME } from './lib/nav'
import { AccountsPage } from './pages/accounting/AccountsPage'
import { BillingPage } from './pages/billing/BillingPage'
import { SignupPage, SignupSuccessPage } from './pages/billing/SignupPage'
import { DashboardPage } from './pages/dashboard/DashboardPage'
import { ListPage } from './pages/lists/ListPage'
import { BoardPage } from './pages/loads/BoardPage'
import { LoadDetailPage } from './pages/loads/LoadDetailPage'
import { LoadFormPage } from './pages/loads/LoadFormPage'
import { SearchPage } from './pages/loads/SearchPage'
import { CompaniesPage } from './pages/platform/CompaniesPage'
import { PlatformUsersPage } from './pages/platform/PlatformUsersPage'
import { AuditLogPage } from './pages/settings/AuditLogPage'
import { CompanyPage } from './pages/settings/CompanyPage'
import { SettingsLayout } from './pages/settings/SettingsLayout'
import { UsersPage } from './pages/settings/UsersPage'

/** Each role starts on its own home page. */
function Home() {
  return <Navigate to={HOME[useAccess().role]} replace />
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/change-password" element={<ChangePasswordPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/signup/success" element={<SignupSuccessPage />} />
      <Route element={<RequireRole />}>
        <Route element={<AppShell />}>
          <Route index element={<Home />} />
          <Route element={<RequireRole roles={['super_admin']} platform />}>
            <Route path="/platform/companies" element={<CompaniesPage />} />
            <Route path="/platform/users" element={<PlatformUsersPage />} />
          </Route>
          <Route element={<RequireRole roles={['admin', 'dispatcher']} />}>
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/board" element={<BoardPage />} />
            <Route path="/loads" element={<SearchPage />} />
            <Route path="/loads/new" element={<LoadFormPage />} />
            <Route path="/loads/:id/edit" element={<LoadFormPage />} />
            <Route path="/lists/:list" element={<ListPage />} />
          </Route>
          <Route
            element={
              <RequireRole roles={['admin', 'dispatcher', 'accounts']} />
            }
          >
            <Route path="/loads/:id" element={<LoadDetailPage />} />
          </Route>
          <Route element={<RequireRole roles={['admin', 'accounts']} />}>
            <Route path="/accounts" element={<AccountsPage />} />
          </Route>
          <Route element={<RequireRole roles={['admin']} />}>
            <Route path="/settings" element={<SettingsLayout />}>
              <Route index element={<CompanyPage />} />
              <Route path="users" element={<UsersPage />} />
              <Route path="audit" element={<AuditLogPage />} />
            </Route>
            <Route path="/billing" element={<BillingPage />} />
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
