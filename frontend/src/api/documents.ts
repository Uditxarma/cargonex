import { apiUrl } from './client'

export type DocType = 'ratecon' | 'driver-sheet' | 'bol' | 'invoice'

/** Inline PDF; the browser opens it with the session cookie. */
export const documentUrl = (loadId: string, doc: DocType) =>
  apiUrl(`/loads/${loadId}/documents/${doc}.pdf`)
