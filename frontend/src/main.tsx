import {
  MutationCache,
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import App from './App'
import { ApiError } from './api/client'
import { ME_KEY } from './auth/useMe'
import { Toaster } from './components/Toaster'
import './index.css'

// Any 401 that survived the refresh retry means the session is gone (expired or deactivated):
// clearing "me" makes RequireRole send the user to the login page.
const signedOut = (e: Error) => {
  if (e instanceof ApiError && e.status === 401)
    queryClient.setQueryData(ME_KEY, null)
}
const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: signedOut }),
  mutationCache: new MutationCache({ onError: signedOut }),
  defaultOptions: {
    queries: {
      retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
    },
  },
})

// A data router (one splat route around <App/>'s <Routes>) so forms can use useBlocker.
const router = createBrowserRouter([{ path: '*', element: <App /> }])

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
      <Toaster />
    </QueryClientProvider>
  </StrictMode>,
)
