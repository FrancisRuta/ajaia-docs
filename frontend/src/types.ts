/** Shared domain types, mirroring the backend API contract. */

export interface User {
  id: string;
  email: string;
  name: string;
}

export type Access = 'owner' | 'write' | 'read';

export type Permission = 'read' | 'write';

export interface DocumentSummary {
  id: string;
  title: string;
  owner: User;
  access: Access;
  created_at: string;
  updated_at: string;
}

export interface Share {
  user: User;
  permission: Permission;
}

export interface DocumentDetail {
  id: string;
  title: string;
  /** Rich-text HTML accepted by the API and rendered into the contentEditable surface. */
  content: string;
  owner: User;
  access: Access;
  created_at: string;
  updated_at: string;
  shares: Share[];
}

export interface DocumentLists {
  owned: DocumentSummary[];
  shared: DocumentSummary[];
}

export interface DocumentPatch {
  title?: string;
  content?: string;
}

/** A saved snapshot of a document (newest first in the versions list). */
export interface VersionSummary {
  id: string;
  document_id: string;
  title: string;
  created_by: User | null;
  created_at: string;
}

/** A snapshot including its sanitized HTML content. */
export interface VersionDetail extends VersionSummary {
  content: string;
}
