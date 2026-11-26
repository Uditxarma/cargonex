import { api, apiUrl } from './client'

export type DocType = 'ratecon' | 'driver-sheet' | 'bol' | 'invoice'

/** Inline PDF; the browser opens it with the session cookie. */
export const documentUrl = (loadId: string, doc: DocType) =>
  apiUrl(`/loads/${loadId}/documents/${doc}.pdf`)

export const emailDocument = (
  loadId: string,
  doc: DocType,
  body: { to: string[]; cc: string[]; message: string | null },
) =>
  api<{ sent: boolean; detail: string }>(
    `/loads/${loadId}/documents/${doc}/email`,
    { method: 'POST', body },
  )
