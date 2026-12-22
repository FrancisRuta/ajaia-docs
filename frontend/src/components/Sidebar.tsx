import { useRef, type ChangeEvent } from 'react';
import { formatUpdated } from '../lib/format';
import type { DocumentLists, DocumentSummary, User } from '../types';
import { IconDocument, IconPlus, IconTrash, IconUpload } from './icons';

interface SidebarProps {
  users: User[];
  usersLoading: boolean;
  userId: string | null;
  onSwitchUser: (userId: string) => void;
  lists: DocumentLists | null;
  listsLoading: boolean;
  listsError: string | null;
  onRetryLists: () => void;
  activeId: string | null;
  onOpen: (id: string) => void;
  onCreate: () => void;
  onUpload: (file: File) => void;
  onDelete: (summary: DocumentSummary) => void;
  creating: boolean;
  uploading: boolean;
}

interface DocumentRowProps {
  doc: DocumentSummary;
  active: boolean;
  onOpen: (id: string) => void;
  onDelete: (summary: DocumentSummary) => void;
}

function DocumentRow({ doc, active, onOpen, onDelete }: DocumentRowProps) {
  const label = doc.title || 'Untitled document';
  const meta =
    doc.access === 'owner'
      ? `Updated ${formatUpdated(doc.updated_at)}`
      : `By ${doc.owner.name || doc.owner.email} · ${doc.access === 'write' ? 'Can edit' : 'View only'}`;

  return (
    <li className={active ? 'doc-item is-active' : 'doc-item'}>
      <button
        type="button"
        className="doc-item__open"
        onClick={() => onOpen(doc.id)}
        aria-current={active ? 'page' : undefined}
        title={label}
      >
        <span className="doc-item__title">{label}</span>
        <span className="doc-item__meta">{meta}</span>
      </button>
      {doc.access === 'owner' && (
        <button
          type="button"
          className="doc-item__delete"
          aria-label={`Delete ${label}`}
          title="Delete document"
          onClick={() => onDelete(doc)}
        >
          <IconTrash size={16} />
        </button>
      )}
    </li>
  );
}

export function Sidebar({
  users,
  usersLoading,
  userId,
  onSwitchUser,
  lists,
  listsLoading,
  listsError,
  onRetryLists,
  activeId,
  onOpen,
  onCreate,
  onUpload,
  onDelete,
  creating,
  uploading,
}: SidebarProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);

  function handleFilePicked(event: ChangeEvent<HTMLInputElement>): void {
    const file = event.target.files?.[0];
    // Reset the input so picking the same file again still fires a change event.
    event.target.value = '';
    if (file) onUpload(file);
  }

  function renderSection(
    headingId: string,
    heading: string,
    items: DocumentSummary[] | undefined,
    emptyText: string,
  ) {
    return (
      <section className="sidebar__section" aria-labelledby={headingId}>
        <div className="sidebar__section-head">
          <h2 id={headingId} className="sidebar__heading">
            {heading}
          </h2>
          {items && <span className="sidebar__count">{items.length}</span>}
        </div>
        {listsLoading && !lists ? (
          <p className="sidebar__placeholder">Loading…</p>
        ) : !lists ? (
          listsError ? (
            <p className="sidebar__placeholder">Documents couldn’t be loaded.</p>
          ) : null
        ) : items && items.length > 0 ? (
          <ul className="doc-list">
            {items.map((item) => (
              <DocumentRow
                key={item.id}
                doc={item}
                active={item.id === activeId}
                onOpen={onOpen}
                onDelete={onDelete}
              />
            ))}
          </ul>
        ) : (
          <p className="sidebar__placeholder">{emptyText}</p>
        )}
      </section>
    );
  }

  return (
    <aside className="sidebar" aria-label="Documents">
      <div className="sidebar__brand">
        <span className="sidebar__logo" aria-hidden="true">
          <IconDocument size={20} />
        </span>
        <span className="sidebar__brand-name">Ajaia Docs</span>
      </div>

      <div className="sidebar__account">
        <label htmlFor="account-select" className="sidebar__label">
          Signed in as
        </label>
        <select
          id="account-select"
          className="account-select"
          value={userId ?? ''}
          onChange={(event) => onSwitchUser(event.target.value)}
          disabled={usersLoading || users.length === 0}
        >
          {users.length === 0 && (
            <option value="">{usersLoading ? 'Loading accounts…' : 'No accounts available'}</option>
          )}
          {users.map((user) => (
            <option key={user.id} value={user.id}>
              {user.name} — {user.email}
            </option>
          ))}
        </select>
      </div>

      <div className="sidebar__actions">
        <button
          type="button"
          className="btn btn--primary btn--block"
          onClick={onCreate}
          disabled={!userId || creating || uploading}
        >
          {creating ? (
            <span className="spinner spinner--sm" aria-hidden="true" />
          ) : (
            <IconPlus size={18} />
          )}
          {creating ? 'Creating…' : 'New document'}
        </button>

        <button
          type="button"
          className="btn btn--outline btn--block"
          onClick={() => fileInputRef.current?.click()}
          disabled={!userId || uploading || creating}
        >
          {uploading ? (
            <span className="spinner spinner--sm" aria-hidden="true" />
          ) : (
            <IconUpload size={18} />
          )}
          {uploading ? 'Uploading…' : 'Upload file'}
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".txt,.md,.docx"
          className="sr-only"
          tabIndex={-1}
          aria-hidden="true"
          onChange={handleFilePicked}
          disabled={!userId || uploading || creating}
        />
        <p className="sidebar__hint">.txt, .md or .docx, up to 10 MB</p>
      </div>

      {listsError && (
        <div className="sidebar__error" role="alert">
          <span>{listsError}</span>
          <button type="button" className="link-button" onClick={onRetryLists}>
            Retry
          </button>
        </div>
      )}

      {renderSection(
        'owned-heading',
        'Owned',
        lists?.owned,
        'No documents yet. Create a new one or upload a file.',
      )}
      {renderSection(
        'shared-heading',
        'Shared with me',
        lists?.shared,
        'Nothing has been shared with you yet.',
      )}
    </aside>
  );
}
