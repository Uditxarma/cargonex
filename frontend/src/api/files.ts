import { api, qs } from './client'

export type FileCategory = 'pod' | 'bol' | 'ratecon' | 'other'

export type StoredFile = {
  id: string
  created_at: string
  entity_type: string
  entity_id: string
  original_name: string
  content_type: string
  size_bytes: number
  category: FileCategory
}

export const listFiles = (entityType: string, entityId: string) =>
  api<StoredFile[]>(
    `/files${qs({ entity_type: entityType, entity_id: entityId })}`,
  )

export function uploadFile(
  entityType: string,
  entityId: string,
  category: FileCategory,
  file: File,
) {
  const form = new FormData()
  form.append('entity_type', entityType)
  form.append('entity_id', entityId)
  form.append('category', category)
  form.append('file', file)
  return api<StoredFile>('/files', { method: 'POST', body: form })
}

/** S3 gives a 5-minute presigned link; local mode gives our own download URL. */
export const fileUrl = (id: string) => api<{ url: string }>(`/files/${id}/url`)

export const deleteFile = (id: string) =>
  api<void>(`/files/${id}`, { method: 'DELETE' })
