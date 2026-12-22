import type {
  Access,
  DocumentDetail,
  DocumentLists,
  DocumentPatch,
  DocumentSummary,
  Permission,
  Share,
  User,
  VersionDetail,
  VersionSummary,
} from './types';

/**
 * Base URL for the FastAPI backend. Configure with VITE_API_BASE_URL.
 *
 * An explicitly empty value at build time builds same-origin relative requests
 * (`/api/...`), which is what single-origin production hosting needs. Only an
 * absent variable falls back to http://localhost:8000 for local development —
 * do not use a truthiness fallback here, or the empty override would be lost.
 */
const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000';
export const API_BASE_URL = configuredBaseUrl.trim().replace(/\/+$/, '');

/** An error returned by the API (or a transport failure, status === 0). */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

/** Raw shapes as they arrive over the wire (ids may be numbers or strings). */
type RawId = string | number;

interface RawUser {
  id: RawId;
  email: string;
  name: string;
}

interface RawSummary {
  id: RawId;
  title: string;
  owner: RawUser;
  access: Access;
  created_at: string;
  updated_at: string;
}

interface RawShare {
  user: RawUser;
  permission: Permission;
}

interface RawDetail {
  id: RawId;
  title: string;
  content: string;
  owner: RawUser;
  access: Access;
  created_at: string;
  updated_at: string;
  shares?: RawShare[];
}

interface RawLists {
  owned: RawSummary[];
  shared: RawSummary[];
}

interface RawShareList {
  shares: RawShare[];
}

interface RawVersionSummary {
  id: RawId;
  document_id: RawId;
  title: string;
  created_by: RawUser | null;
  created_at: string;
}

interface RawVersionDetail extends RawVersionSummary {
  content?: string | null;
}

interface RawVersionList {
  versions: RawVersionSummary[];
}

function normalizeUser(raw: RawUser): User {
  return { id: String(raw.id), email: raw.email, name: raw.name };
}

function normalizeSummary(raw: RawSummary): DocumentSummary {
  return {
    id: String(raw.id),
    title: raw.title,
    owner: normalizeUser(raw.owner),
    access: raw.access,
    created_at: raw.created_at,
    updated_at: raw.updated_at,
  };
}

function normalizeShare(raw: RawShare): Share {
  return { user: normalizeUser(raw.user), permission: raw.permission };
}

function normalizeDetail(raw: RawDetail): DocumentDetail {
  return {
    id: String(raw.id),
    title: raw.title,
    // The API stores HTML; tolerate a null/absent value defensively.
    content: typeof raw.content === 'string' ? raw.content : '',
    owner: normalizeUser(raw.owner),
    access: raw.access,
    created_at: raw.created_at,
    updated_at: raw.updated_at,
    shares: Array.isArray(raw.shares) ? raw.shares.map(normalizeShare) : [],
  };
}

function normalizeVersionSummary(raw: RawVersionSummary): VersionSummary {
  return {
    id: String(raw.id),
    document_id: String(raw.document_id),
    title: typeof raw.title === 'string' ? raw.title : '',
    created_by: raw.created_by ? normalizeUser(raw.created_by) : null,
    created_at: raw.created_at,
  };
}

function normalizeVersionDetail(raw: RawVersionDetail): VersionDetail {
  return {
    ...normalizeVersionSummary(raw),
    content: typeof raw.content === 'string' ? raw.content : '',
  };
}

/** Turn an arbitrary thrown value into a readable message for the UI. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error && error.message) return error.message;
  return 'Something went wrong. Please try again.';
}

function detailFromPayload(payload: unknown): string | null {
  if (!payload || typeof payload !== 'object' || !('detail' in payload)) return null;
  const detail = (payload as { detail: unknown }).detail;
  if (typeof detail === 'string') return detail;
  // FastAPI 422 validation errors arrive as an array of {loc, msg, type}.
  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (typeof item === 'string') return item;
        if (item && typeof item === 'object' && 'msg' in item) {
          const msg = (item as { msg: unknown }).msg;
          return typeof msg === 'string' ? msg : null;
        }
        return null;
      })
      .filter((part): part is string => Boolean(part));
    if (parts.length > 0) return parts.join('; ');
  }
  return null;
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE';
  /** Selected account; sent as the X-User-Id header on all document calls. */
  userId?: string;
  /** JSON request body. */
  json?: unknown;
  /** Multipart request body (takes precedence over `json`). */
  formData?: FormData;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.userId) headers['X-User-Id'] = options.userId;

  let body: BodyInit | undefined;
  if (options.formData) {
    // Do not set Content-Type: the browser must add the multipart boundary.
    body = options.formData;
  } else if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.json);
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body,
    });
  } catch {
    throw new ApiError(
      0,
      'Cannot reach the server. Check that the API is running and try again.',
    );
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}.`;
    try {
      const payload: unknown = await response.json();
      const detail = detailFromPayload(payload);
      if (detail) message = detail;
    } catch {
      // Non-JSON error body; keep the generic message.
    }
    throw new ApiError(response.status, message);
  }

  if (response.status === 204) return undefined as T;
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(response.status, 'The server returned an unreadable response.');
  }
}

/** GET /api/users — seeded accounts (no X-User-Id required). */
export async function fetchUsers(): Promise<User[]> {
  const raw = await request<RawUser[]>('/api/users');
  return raw.map(normalizeUser);
}

/** GET /api/documents — documents owned by and shared with the selected user. */
export async function fetchDocuments(userId: string): Promise<DocumentLists> {
  const raw = await request<RawLists>('/api/documents', { userId });
  return {
    owned: raw.owned.map(normalizeSummary),
    shared: raw.shared.map(normalizeSummary),
  };
}

/** POST /api/documents — create a document (201 returns the full detail). */
export async function createDocument(
  userId: string,
  input: { title?: string; content?: string } = {},
): Promise<DocumentDetail> {
  const raw = await request<RawDetail>('/api/documents', {
    method: 'POST',
    userId,
    json: input,
  });
  return normalizeDetail(raw);
}

/** GET /api/documents/{id} — full document detail. */
export async function fetchDocument(userId: string, id: string): Promise<DocumentDetail> {
  const raw = await request<RawDetail>(`/api/documents/${encodeURIComponent(id)}`, {
    userId,
  });
  return normalizeDetail(raw);
}

/** PATCH /api/documents/{id} — update title and/or content. */
export async function updateDocument(
  userId: string,
  id: string,
  patch: DocumentPatch,
): Promise<DocumentDetail> {
  const raw = await request<RawDetail>(`/api/documents/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    userId,
    json: patch,
  });
  return normalizeDetail(raw);
}

/** DELETE /api/documents/{id} — 204 on success. */
export async function deleteDocument(userId: string, id: string): Promise<void> {
  await request<void>(`/api/documents/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    userId,
  });
}

/** POST /api/documents/{id}/share — grant read/write access by email. */
export async function shareDocument(
  userId: string,
  id: string,
  email: string,
  permission: Permission,
): Promise<Share[]> {
  const raw = await request<RawShareList>(
    `/api/documents/${encodeURIComponent(id)}/share`,
    {
      method: 'POST',
      userId,
      json: { email, permission },
    },
  );
  return Array.isArray(raw.shares) ? raw.shares.map(normalizeShare) : [];
}

/** DELETE /api/documents/{id}/share/{userId} — revoke a share (204). */
export async function revokeShare(
  userId: string,
  id: string,
  sharedWithUserId: string,
): Promise<void> {
  await request<void>(
    `/api/documents/${encodeURIComponent(id)}/share/${encodeURIComponent(sharedWithUserId)}`,
    { method: 'DELETE', userId },
  );
}

/** GET /api/documents/{id}/versions — snapshot history, newest first. */
export async function fetchVersions(
  userId: string,
  id: string,
): Promise<VersionSummary[]> {
  const raw = await request<RawVersionList>(
    `/api/documents/${encodeURIComponent(id)}/versions`,
    { userId },
  );
  const versions = Array.isArray(raw.versions)
    ? raw.versions.map(normalizeVersionSummary)
    : [];
  // The contract already returns newest first; sort defensively so an older
  // snapshot never appears above a newer one.
  return versions.sort((a, b) => {
    const left = Date.parse(a.created_at);
    const right = Date.parse(b.created_at);
    if (Number.isNaN(left) || Number.isNaN(right)) return 0;
    return right - left;
  });
}

/** GET /api/documents/{id}/versions/{versionId} — snapshot with content. */
export async function fetchVersion(
  userId: string,
  id: string,
  versionId: string,
): Promise<VersionDetail> {
  const raw = await request<RawVersionDetail>(
    `/api/documents/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}`,
    { userId },
  );
  return normalizeVersionDetail(raw);
}

/** POST /api/documents/{id}/versions/{versionId}/restore — restore a snapshot. */
export async function restoreVersion(
  userId: string,
  id: string,
  versionId: string,
): Promise<DocumentDetail> {
  const raw = await request<RawDetail>(
    `/api/documents/${encodeURIComponent(id)}/versions/${encodeURIComponent(versionId)}/restore`,
    { method: 'POST', userId },
  );
  return normalizeDetail(raw);
}

/**
 * GET /api/documents/{id}/export/pdf — download the generated PDF.
 *
 * The response is binary, so this bypasses the JSON request helper. Non-OK
 * responses still carry {"detail": string} and become an ApiError.
 */
export async function exportDocumentPdf(userId: string, id: string): Promise<Blob> {
  let response: Response;
  try {
    response = await fetch(
      `${API_BASE_URL}/api/documents/${encodeURIComponent(id)}/export/pdf`,
      { method: 'GET', headers: { 'X-User-Id': userId } },
    );
  } catch {
    throw new ApiError(
      0,
      'Cannot reach the server. Check that the API is running and try again.',
    );
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}.`;
    try {
      const payload: unknown = await response.json();
      const detail = detailFromPayload(payload);
      if (detail) message = detail;
    } catch {
      // Non-JSON error body; keep the generic message.
    }
    throw new ApiError(response.status, message);
  }

  try {
    return await response.blob();
  } catch {
    throw new ApiError(response.status, 'The server returned an unreadable response.');
  }
}

/** POST /api/documents/upload — multipart upload of a .txt/.md/.docx file (201). */
export async function uploadDocument(
  userId: string,
  file: File,
  title?: string,
): Promise<DocumentDetail> {
  const formData = new FormData();
  formData.append('file', file);
  if (title) formData.append('title', title);
  const raw = await request<RawDetail>('/api/documents/upload', {
    method: 'POST',
    userId,
    formData,
  });
  return normalizeDetail(raw);
}
