// The one fetch wrapper. Auth lives in httpOnly cookies, so there is no token to handle here.

export class ApiError extends Error {
  status: number
  fieldErrors: Record<string, string>

  constructor(
    status: number,
    message: string,
    fieldErrors: Record<string, string> = {},
  ) {
    super(message)
    this.status = status
    this.fieldErrors = fieldErrors
  }
}

// The backend rejects POST/PUT/PATCH/DELETE without this header (CSRF check).
const HEADERS = { 'X-Requested-With': 'cargonex' }

// Concurrent 401s share one refresh call; a second refresh would reuse a rotated token.
let refreshing: Promise<boolean> | null = null
function refreshSession(): Promise<boolean> {
  refreshing ??= fetch('/api/v1/auth/refresh', {
    method: 'POST',
    headers: HEADERS,
  })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => (refreshing = null))
  return refreshing
}

type Options = {
  method?: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE'
  body?: unknown
}

export async function api<T>(
  path: string,
  { method = 'GET', body }: Options = {},
): Promise<T> {
  const isForm = body instanceof FormData // the browser sets the multipart boundary
  const send = () =>
    fetch(`/api/v1${path}`, {
      method,
      headers:
        body === undefined || isForm
          ? HEADERS
          : { ...HEADERS, 'Content-Type': 'application/json' },
      body: isForm
        ? body
        : body === undefined
          ? undefined
          : JSON.stringify(body),
    })

  let res = await send()
  // Access token lasts 15 minutes; swap the refresh cookie for a new pair and try once more.
  if (
    res.status === 401 &&
    !path.startsWith('/auth/login') &&
    (await refreshSession())
  ) {
    res = await send()
  }
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    const detail =
      typeof err.detail === 'string' ? err.detail : 'Something went wrong.'
    throw new ApiError(res.status, detail, err.field_errors)
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}

/** Build "?a=1&b=2" from an object, skipping blanks. Arrays repeat the key. */
export function qs(params: Record<string, unknown>) {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value))
      value.forEach((v) => search.append(key, String(v)))
    else search.set(key, String(value))
  }
  const s = search.toString()
  return s ? `?${s}` : ''
}

/** URL for a GET the browser opens itself (PDFs, CSV downloads). Cookies carry the auth. */
export const apiUrl = (path: string) => `/api/v1${path}`
