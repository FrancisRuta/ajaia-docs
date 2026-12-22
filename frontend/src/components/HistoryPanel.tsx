import { useEffect, useRef, useState } from 'react';
import { errorMessage, fetchVersion, fetchVersions } from '../api';
import { formatUpdatedFull } from '../lib/format';
import { sanitizeHtml } from '../lib/sanitize';
import type { Access, VersionDetail, VersionSummary } from '../types';
import { IconClose, IconRefresh } from './icons';

interface HistoryPanelProps {
  docId: string;
  userId: string;
  access: Access;
  /**
   * Restore a snapshot as the current document. Only called for owner/write
   * access; the app flushes pending edits, performs the restore and remounts
   * the editor. Rejects with an error when the restore fails.
   */
  onRestore: (versionId: string) => Promise<void>;
  onClose?: () => void;
}

const DEFAULT_TITLE = 'Untitled document';

function authorLabel(version: VersionSummary): string {
  const author = version.created_by;
  if (!author) return 'Unknown';
  return author.name || author.email || 'Unknown';
}

function timestampLabel(value: string): string {
  return formatUpdatedFull(value) || value;
}

/**
 * Version history for the open document: a newest-first list of snapshots and
 * a read-only preview of the selected one. The preview is sanitized in the
 * browser as well as on the server, so snapshot HTML can never run scripts.
 */
export function HistoryPanel({
  docId,
  userId,
  access,
  onRestore,
  onClose,
}: HistoryPanelProps) {
  const canRestore = access === 'owner' || access === 'write';

  const [versions, setVersions] = useState<VersionSummary[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listError, setListError] = useState<string | null>(null);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<VersionDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  const [refreshTick, setRefreshTick] = useState(0);
  const [restoring, setRestoring] = useState(false);
  const [restoreError, setRestoreError] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const selectedIdRef = useRef<string | null>(null);
  const restoreBusyRef = useRef(false);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  /* -------------------------------- versions list ------------------------------- */
  useEffect(() => {
    let cancelled = false;
    setListLoading(true);
    setListError(null);

    fetchVersions(userId, docId)
      .then((loaded) => {
        if (cancelled) return;
        setVersions(loaded);
        // Drop the selection if that snapshot is no longer in the list.
        const selected = selectedIdRef.current;
        if (selected && !loaded.some((version) => version.id === selected)) {
          selectedIdRef.current = null;
          setSelectedId(null);
          setDetail(null);
          setDetailError(null);
          setDetailLoading(false);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) setListError(errorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setListLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [userId, docId, refreshTick]);

  /* --------------------------------- snapshot detail ------------------------------ */
  useEffect(() => {
    if (!selectedId) return;
    let cancelled = false;
    setDetailLoading(true);
    setDetailError(null);
    setDetail(null);

    fetchVersion(userId, docId, selectedId)
      .then((loaded) => {
        if (!cancelled) setDetail(loaded);
      })
      .catch((error: unknown) => {
        if (!cancelled) setDetailError(errorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setDetailLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [userId, docId, selectedId, refreshTick]);

  function selectVersion(versionId: string): void {
    if (restoring || restoreBusyRef.current) return;
    selectedIdRef.current = versionId;
    setSelectedId(versionId);
    setRestoreError(null);
  }

  function refresh(): void {
    if (restoring || restoreBusyRef.current) return;
    setRestoreError(null);
    setRefreshTick((tick) => tick + 1);
  }

  async function handleRestore(): Promise<void> {
    if (!detail || !canRestore || restoring || restoreBusyRef.current) return;
    const label = detail.title || DEFAULT_TITLE;
    const confirmed = window.confirm(
      `Restore the version “${label}” from ${timestampLabel(detail.created_at)}? ` +
        'The current document content and title will be replaced by this snapshot.',
    );
    if (!confirmed) return;

    restoreBusyRef.current = true;
    setRestoring(true);
    setRestoreError(null);
    try {
      await onRestore(detail.id);
      // On success the app remounts the editor (and this panel), so there is
      // nothing more to update here.
    } catch (error) {
      if (mountedRef.current) setRestoreError(errorMessage(error));
    } finally {
      restoreBusyRef.current = false;
      if (mountedRef.current) setRestoring(false);
    }
  }

  return (
    <section className="history-panel" aria-labelledby="history-panel-title">
      <div className="history-panel__head">
        <div className="history-panel__heading">
          <h2 id="history-panel-title" className="history-panel__title">
            Version history
          </h2>
          <p className="history-panel__subtitle">
            Snapshots of this document, newest first. Select one to preview it.
          </p>
        </div>
        <div className="history-panel__head-actions">
          <button
            type="button"
            className="btn btn--small btn--outline"
            title="Refresh version history"
            onClick={refresh}
            disabled={listLoading || restoring}
          >
            <IconRefresh size={14} /> Refresh
          </button>
          {onClose && (
            <button
              type="button"
              className="icon-button"
              aria-label="Close version history"
              title="Close"
              onClick={onClose}
            >
              <IconClose size={18} />
            </button>
          )}
        </div>
      </div>

      <div className="history-panel__body">
        <div className="history-panel__list" aria-busy={listLoading || undefined}>
          {listLoading && versions.length === 0 && (
            <p className="history-state" role="status">
              <span className="spinner spinner--sm" aria-hidden="true" /> Loading versions…
            </p>
          )}

          {listError && (
            <div className="history-state history-state--error" role="alert">
              <p className="history-state__text">
                Couldn’t load version history: {listError}
              </p>
              <button
                type="button"
                className="btn btn--small btn--outline"
                onClick={refresh}
                disabled={listLoading || restoring}
              >
                Try again
              </button>
            </div>
          )}

          {!listLoading && !listError && versions.length === 0 && (
            <p className="history-state">
              No versions yet. Snapshots appear here as the document is edited.
            </p>
          )}

          {versions.length > 0 && (
            <ul className="history-list" aria-label="Document versions">
              {versions.map((version) => {
                const selected = selectedId === version.id;
                return (
                  <li key={version.id}>
                    <button
                      type="button"
                      className={selected ? 'history-item is-selected' : 'history-item'}
                      aria-pressed={selected}
                      disabled={restoring}
                      onClick={() => selectVersion(version.id)}
                    >
                      <span className="history-item__title">
                        {version.title || DEFAULT_TITLE}
                      </span>
                      <span className="history-item__meta">
                        <span className="history-item__author">{authorLabel(version)}</span>
                        <span className="history-item__time">
                          {timestampLabel(version.created_at)}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="history-panel__preview" aria-live="polite">
          {!selectedId && !detailLoading && (
            <p className="history-state">Select a version to preview its content.</p>
          )}

          {detailLoading && (
            <p className="history-state" role="status">
              <span className="spinner spinner--sm" aria-hidden="true" /> Loading snapshot…
            </p>
          )}

          {detailError && !detailLoading && (
            <div className="history-state history-state--error" role="alert">
              <p className="history-state__text">
                Couldn’t load this version: {detailError}
              </p>
              <button
                type="button"
                className="btn btn--small btn--outline"
                onClick={refresh}
                disabled={restoring}
              >
                Try again
              </button>
            </div>
          )}

          {detail && !detailLoading && !detailError && (
            <>
              <div className="history-preview__head">
                <div className="history-preview__heading">
                  <h3 className="history-preview__title">
                    {detail.title || DEFAULT_TITLE}
                  </h3>
                  <p className="history-preview__meta">
                    Saved {timestampLabel(detail.created_at)} by {authorLabel(detail)}
                  </p>
                </div>
                {canRestore ? (
                  <button
                    type="button"
                    className="btn btn--small btn--primary"
                    title="Restore this version as the current document"
                    onClick={() => void handleRestore()}
                    disabled={restoring}
                  >
                    {restoring ? (
                      <>
                        <span className="spinner spinner--sm" aria-hidden="true" /> Restoring…
                      </>
                    ) : (
                      'Restore this version'
                    )}
                  </button>
                ) : (
                  <span className="chip chip--read">View only</span>
                )}
              </div>

              {!canRestore && (
                <p className="history-preview__note">
                  Only the owner and people with edit access can restore a version.
                </p>
              )}

              {restoreError && (
                <div className="notice notice--error history-preview__error" role="alert">
                  <div className="notice__body">
                    <strong>Restore failed.</strong> {restoreError} Your current content is
                    unchanged.
                  </div>
                </div>
              )}

              <div className="history-preview__content-wrap">
                {detail.content ? (
                  <div
                    className="editor-content history-preview__content"
                    // Server-sanitized by the API; sanitizeHtml is a second,
                    // client-side guard against scripts/event handlers.
                    dangerouslySetInnerHTML={{ __html: sanitizeHtml(detail.content) }}
                  />
                ) : (
                  <p className="history-state history-preview__empty">
                    This snapshot is empty.
                  </p>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </section>
  );
}
