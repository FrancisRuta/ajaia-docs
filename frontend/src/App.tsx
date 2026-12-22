import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import {
  ApiError,
  createDocument,
  deleteDocument,
  errorMessage,
  fetchDocument,
  fetchDocuments,
  fetchUsers,
  restoreVersion,
  uploadDocument,
} from './api';
import { DocumentEditor, type EditorHandle } from './components/DocumentEditor';
import { Sidebar } from './components/Sidebar';
import { IconClose, IconDocument, IconPlus, IconRefresh } from './components/icons';
import { titleFromFilename } from './lib/format';
import type {
  DocumentDetail,
  DocumentLists,
  DocumentSummary,
  Share,
  User,
} from './types';

const USER_STORAGE_KEY = 'ajaia-docs:selected-user';
const HASH_PREFIX = '#/doc/';
const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
const DEFAULT_TITLE = 'Untitled document';

type ToastKind = 'success' | 'error' | 'info';

interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
}

function parseDocIdFromHash(hash: string): string | null {
  if (!hash.startsWith(HASH_PREFIX)) return null;
  const raw = hash.slice(HASH_PREFIX.length);
  if (!raw) return null;
  try {
    return decodeURIComponent(raw);
  } catch {
    return raw;
  }
}

function docHash(id: string): string {
  return `${HASH_PREFIX}${encodeURIComponent(id)}`;
}

function clearLocationHash(): void {
  if (window.location.hash) {
    window.history.replaceState(
      null,
      '',
      `${window.location.pathname}${window.location.search}`,
    );
  }
}

function restoreLocationHash(id: string | null): void {
  window.history.replaceState(
    null,
    '',
    `${window.location.pathname}${window.location.search}${id ? docHash(id) : ''}`,
  );
}

function readStoredUserId(): string | null {
  try {
    return window.localStorage.getItem(USER_STORAGE_KEY);
  } catch {
    return null;
  }
}

function storeUserId(id: string): void {
  try {
    window.localStorage.setItem(USER_STORAGE_KEY, id);
  } catch {
    // Storage can be unavailable (private mode); the in-memory selection still works.
  }
}

function uploadValidationError(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!name.endsWith('.txt') && !name.endsWith('.md') && !name.endsWith('.docx')) {
    return 'Unsupported file type. Choose a .txt, .md or .docx file.';
  }
  if (file.size > MAX_UPLOAD_BYTES) {
    return 'That file is too large. The maximum upload size is 10 MB.';
  }
  return null;
}

export default function App() {
  /* --------------------------------- accounts -------------------------------- */
  const [users, setUsers] = useState<User[]>([]);
  const [usersLoading, setUsersLoading] = useState(true);
  const [usersError, setUsersError] = useState<string | null>(null);
  const [usersReloadTick, setUsersReloadTick] = useState(0);
  const [userId, setUserId] = useState<string | null>(null);

  /* -------------------------------- documents -------------------------------- */
  const [lists, setLists] = useState<DocumentLists | null>(null);
  const [listsLoading, setListsLoading] = useState(false);
  const [listsError, setListsError] = useState<string | null>(null);
  const [listsReloadTick, setListsReloadTick] = useState(0);

  const [docId, setDocId] = useState<string | null>(() =>
    parseDocIdFromHash(window.location.hash),
  );
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [docLoading, setDocLoading] = useState<boolean>(
    () => parseDocIdFromHash(window.location.hash) !== null,
  );
  const [docError, setDocError] = useState<string | null>(null);
  const [docReloadTick, setDocReloadTick] = useState(0);
  // Incremented on every successful load so the editor remounts with fresh content.
  const [editorNonce, setEditorNonce] = useState(0);
  // Owned here (not by the editor) so an open History panel survives the
  // editor remount after a restore.
  const [historyOpen, setHistoryOpen] = useState(false);

  const [creating, setCreating] = useState(false);
  const [uploading, setUploading] = useState(false);

  /* ---------------------------------- toasts --------------------------------- */
  const [toasts, setToasts] = useState<Toast[]>([]);
  const toastIdRef = useRef(0);

  /* ----------------------------------- refs ---------------------------------- */
  const userIdRef = useRef<string | null>(null);
  const docIdRef = useRef<string | null>(docId);
  const editorRef = useRef<EditorHandle | null>(null);
  const navSeqRef = useRef(0);
  const switchSeqRef = useRef(0);
  const listsUserIdRef = useRef<string | null>(null);

  userIdRef.current = userId;

  const addToast = useCallback((kind: ToastKind, message: string) => {
    const id = ++toastIdRef.current;
    setToasts((previous) => [...previous.slice(-2), { id, kind, message }]);
    window.setTimeout(
      () => {
        setToasts((previous) => previous.filter((toast) => toast.id !== id));
      },
      kind === 'error' ? 7000 : 4500,
    );
  }, []);

  const dismissToast = useCallback((id: number) => {
    setToasts((previous) => previous.filter((toast) => toast.id !== id));
  }, []);

  /** Flush pending editor saves; false means a save failed and state is still dirty. */
  const flushEditor = useCallback(async (): Promise<boolean> => {
    const handle = editorRef.current;
    if (!handle) return true;
    try {
      return await handle.flush();
    } catch {
      return false;
    }
  }, []);

  /* -------------------------------- users load ------------------------------- */
  useEffect(() => {
    let cancelled = false;
    setUsersLoading(true);
    setUsersError(null);

    fetchUsers()
      .then((loaded) => {
        if (cancelled) return;
        setUsers(loaded);
        if (loaded.length === 0) {
          setUsersError('No accounts are available. Seed the backend and try again.');
          return;
        }
        const current = userIdRef.current;
        if (current && loaded.some((user) => user.id === current)) return;

        const stored = readStoredUserId();
        const chosen =
          loaded.find((user) => user.id === stored) ??
          loaded.find((user) => user.name.trim().toLowerCase() === 'alice') ??
          loaded.find((user) => user.email.trim().toLowerCase().startsWith('alice@')) ??
          loaded[0];
        storeUserId(chosen.id);
        userIdRef.current = chosen.id;
        setUserId(chosen.id);
      })
      .catch((error: unknown) => {
        if (!cancelled) setUsersError(errorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setUsersLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [usersReloadTick]);

  /* -------------------------------- lists load ------------------------------- */
  useEffect(() => {
    if (!userId) {
      setLists(null);
      setListsError(null);
      setListsLoading(false);
      return;
    }

    let cancelled = false;
    if (listsUserIdRef.current !== userId) {
      listsUserIdRef.current = userId;
      setLists(null);
      setListsError(null);
    }
    setListsLoading(true);

    fetchDocuments(userId)
      .then((loaded) => {
        if (cancelled) return;
        setLists(loaded);
        setListsError(null);
      })
      .catch((error: unknown) => {
        if (!cancelled) setListsError(errorMessage(error));
      })
      .finally(() => {
        if (!cancelled) setListsLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [userId, listsReloadTick]);

  const refreshLists = useCallback(() => {
    setListsReloadTick((tick) => tick + 1);
  }, []);

  // Switching documents or accounts closes the history panel.
  useEffect(() => {
    setHistoryOpen(false);
  }, [docId, userId]);

  /* -------------------------------- document load ---------------------------- */
  useEffect(() => {
    if (!docId) {
      setDoc(null);
      setDocError(null);
      setDocLoading(false);
      return;
    }
    if (!userId) {
      // Wait for the account to be chosen before requesting the document.
      setDocLoading(true);
      return;
    }

    let cancelled = false;
    setDocLoading(true);
    setDocError(null);

    fetchDocument(userId, docId)
      .then((loaded) => {
        if (cancelled) return;
        setDoc(loaded);
        setDocError(null);
        setEditorNonce((nonce) => nonce + 1);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setDoc(null);
        if (error instanceof ApiError && error.status === 404) {
          docIdRef.current = null;
          setDocId(null);
          clearLocationHash();
          addToast(
            'error',
            'That document isn’t available for this account. It may have been deleted, or shared with someone else.',
          );
        } else {
          setDocError(errorMessage(error));
        }
      })
      .finally(() => {
        if (!cancelled) setDocLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [userId, docId, docReloadTick, addToast]);

  /**
   * Select a document without flushing (callers flush first). Clears the
   * currently open document while the new one loads.
   */
  const applySelection = useCallback((next: string | null) => {
    const previous = docIdRef.current;
    docIdRef.current = next;
    if (next !== previous) {
      setDoc(null);
      setDocError(null);
      setDocLoading(next !== null);
    }
    setDocId(next);
  }, []);

  /* -------------------------------- hash routing ----------------------------- */
  useEffect(() => {
    function handleHashChange(): void {
      const next = parseDocIdFromHash(window.location.hash);
      if (next === docIdRef.current) return;

      const sequence = ++navSeqRef.current;
      void (async () => {
        const saved = await flushEditor();
        if (sequence !== navSeqRef.current) return;

        if (!saved) {
          // Keep the user on the current document rather than dropping unsaved edits.
          const current = docIdRef.current;
          restoreLocationHash(current);
          addToast(
            'error',
            'Couldn’t save your changes, so the document did not switch. Retry the save and try again.',
          );
          return;
        }
        applySelection(next);
      })();
    }

    window.addEventListener('hashchange', handleHashChange);
    return () => window.removeEventListener('hashchange', handleHashChange);
  }, [addToast, applySelection, flushEditor]);

  /* --------------------------------- actions --------------------------------- */

  const navigateToDoc = useCallback(
    (id: string) => {
      const target = docHash(id);
      if (window.location.hash === target) {
        applySelection(id);
        return;
      }
      window.location.hash = target;
    },
    [applySelection],
  );

  const handleOpen = useCallback(
    async (id: string) => {
      if (id === docIdRef.current) return;
      const sequence = ++navSeqRef.current;
      const saved = await flushEditor();
      if (sequence !== navSeqRef.current) return;
      if (!saved) {
        addToast(
          'error',
          'Couldn’t save your changes, so the document did not switch. Retry the save and try again.',
        );
        return;
      }
      if (id === docIdRef.current) return;
      const target = docHash(id);
      if (window.location.hash === target) {
        applySelection(id);
      } else {
        window.location.hash = target;
      }
    },
    [addToast, applySelection, flushEditor],
  );

  const handleSwitchUser = useCallback(
    async (nextUserId: string) => {
      const current = userIdRef.current;
      if (!current || nextUserId === current) return;
      const sequence = ++switchSeqRef.current;
      const saved = await flushEditor();
      if (sequence !== switchSeqRef.current) return;
      if (!saved) {
        addToast(
          'error',
          'Couldn’t save your changes, so the account was not switched. Retry the save and try again.',
        );
        return;
      }
      if (nextUserId === userIdRef.current) return;

      userIdRef.current = nextUserId;
      storeUserId(nextUserId);
      // The open document (and its hash) is kept; it is reloaded for the new
      // account and cleared automatically if that account cannot access it.
      setDoc(null);
      setDocError(null);
      if (docIdRef.current) setDocLoading(true);
      setUserId(nextUserId);
    },
    [addToast, flushEditor],
  );

  const handleCreate = useCallback(async () => {
    const currentUserId = userIdRef.current;
    if (!currentUserId || creating) return;
    setCreating(true);
    try {
      const saved = await flushEditor();
      if (!saved) {
        addToast(
          'error',
          'Couldn’t save your current document, so no new document was created. Retry the save and try again.',
        );
        return;
      }
      if (userIdRef.current !== currentUserId) return;
      const created = await createDocument(currentUserId, {
        title: DEFAULT_TITLE,
        content: '',
      });
      refreshLists();
      navigateToDoc(created.id);
    } catch (error) {
      addToast('error', `Could not create a document: ${errorMessage(error)}`);
    } finally {
      setCreating(false);
    }
  }, [addToast, creating, flushEditor, navigateToDoc, refreshLists]);

  const handleUpload = useCallback(
    async (file: File) => {
      const currentUserId = userIdRef.current;
      if (!currentUserId) return;
      const validation = uploadValidationError(file);
      if (validation) {
        addToast('error', validation);
        return;
      }
      setUploading(true);
      try {
        const saved = await flushEditor();
        if (!saved) {
          addToast(
            'error',
            'Couldn’t save your current document, so the upload was cancelled. Retry the save and try again.',
          );
          return;
        }
        if (userIdRef.current !== currentUserId) return;
        const created = await uploadDocument(
          currentUserId,
          file,
          titleFromFilename(file.name) || undefined,
        );
        refreshLists();
        navigateToDoc(created.id);
        addToast('success', `Uploaded “${created.title}”.`);
      } catch (error) {
        addToast('error', `Upload failed: ${errorMessage(error)}`);
      } finally {
        setUploading(false);
      }
    },
    [addToast, flushEditor, navigateToDoc, refreshLists],
  );

  const handleDelete = useCallback(
    async (summary: DocumentSummary) => {
      const currentUserId = userIdRef.current;
      if (!currentUserId) return;
      const label = summary.title || DEFAULT_TITLE;
      if (!window.confirm(`Delete “${label}”? This can’t be undone.`)) return;

      try {
        if (docIdRef.current === summary.id) {
          const saved = await flushEditor();
          if (!saved) {
            addToast(
              'error',
              'Couldn’t save your changes, so the document was not deleted. Retry the save and try again.',
            );
            return;
          }
        }
        if (userIdRef.current !== currentUserId) return;
        await deleteDocument(currentUserId, summary.id);

        if (docIdRef.current === summary.id) {
          docIdRef.current = null;
          setDocId(null);
          setDoc(null);
          setDocError(null);
          setDocLoading(false);
          clearLocationHash();
        }
        refreshLists();
        addToast('success', `Deleted “${label}”.`);
      } catch (error) {
        addToast('error', `Could not delete the document: ${errorMessage(error)}`);
      }
    },
    [addToast, flushEditor, refreshLists],
  );

  const handleDocSaved = useCallback((detail: DocumentDetail) => {
    setDoc((previous) => {
      if (!previous || previous.id !== detail.id) return previous;
      return {
        ...previous,
        title: detail.title,
        updated_at: detail.updated_at,
        shares: detail.shares,
      };
    });
    setLists((previous) => {
      if (!previous) return previous;
      const patch = (summary: DocumentSummary): DocumentSummary =>
        summary.id === detail.id
          ? { ...summary, title: detail.title, updated_at: detail.updated_at }
          : summary;
      return {
        owned: previous.owned.map(patch),
        shared: previous.shared.map(patch),
      };
    });
  }, []);

  const handleSharesChange = useCallback((shares: Share[]) => {
    setDoc((previous) => (previous ? { ...previous, shares } : previous));
  }, []);

  /**
   * Restore a snapshot as the current document. Pending edits are flushed
   * first, autosave is suspended while the request is in flight, and on
   * success the editor is remounted with the returned content so no stale
   * draft (or stale save) can survive.
   */
  const handleRestoreVersion = useCallback(
    async (versionId: string): Promise<void> => {
      const currentUserId = userIdRef.current;
      const currentDocId = docIdRef.current;
      if (!currentUserId || !currentDocId) {
        throw new Error('Open a document before restoring a version.');
      }

      const saved = await flushEditor();
      if (!saved) {
        throw new Error(
          'Couldn’t save your current changes, so the version was not restored. Retry the save and try again.',
        );
      }
      if (userIdRef.current !== currentUserId || docIdRef.current !== currentDocId) {
        throw new Error(
          'The open document changed before the restore started. Open it again and try once more.',
        );
      }

      // flush() has saved every edit, so suspending cannot lose anything; it
      // only prevents a later autosave from overwriting the restored content.
      editorRef.current?.suspend();

      try {
        const restored = await restoreVersion(currentUserId, currentDocId, versionId);

        if (
          userIdRef.current !== currentUserId ||
          docIdRef.current !== currentDocId ||
          !docIdRef.current
        ) {
          // The user navigated away while the restore was running. Don't
          // overwrite whatever they are looking at now.
          refreshLists();
          addToast('success', `Restored “${restored.title || DEFAULT_TITLE}”.`);
          return;
        }

        setDoc(restored);
        setEditorNonce((nonce) => nonce + 1);
        // The remounted panel reloads the history, including the newest entry.
        setHistoryOpen(true);
        refreshLists();
        addToast('success', `Restored version “${restored.title || DEFAULT_TITLE}”.`);
      } catch (error) {
        // Keep the current editor content; let it autosave again.
        editorRef.current?.resume();
        throw error;
      }
    },
    [addToast, flushEditor, refreshLists],
  );

  /* ---------------------------------- render --------------------------------- */

  const retryUsers = () => setUsersReloadTick((tick) => tick + 1);
  const retryLists = refreshLists;
  const retryDoc = () => setDocReloadTick((tick) => tick + 1);

  let mainContent: ReactNode;

  if (usersError && users.length === 0) {
    mainContent = (
      <div className="state-panel" role="alert">
        <h1 className="state-panel__title">Couldn’t load accounts</h1>
        <p className="state-panel__text">{usersError}</p>
        <button type="button" className="btn btn--primary" onClick={retryUsers}>
          <IconRefresh size={16} /> Try again
        </button>
      </div>
    );
  } else if (!userId) {
    mainContent = (
      <div className="state-panel" role="status">
        <span className="spinner" aria-hidden="true" />
        <h1 className="state-panel__title">Loading accounts…</h1>
        <p className="state-panel__text">Fetching the seeded accounts from the API.</p>
      </div>
    );
  } else if (docLoading && !doc) {
    mainContent = (
      <div className="state-panel" role="status">
        <span className="spinner" aria-hidden="true" />
        <h1 className="state-panel__title">Opening document…</h1>
      </div>
    );
  } else if (docError) {
    mainContent = (
      <div className="state-panel" role="alert">
        <h1 className="state-panel__title">Couldn’t open this document</h1>
        <p className="state-panel__text">{docError}</p>
        <button type="button" className="btn btn--primary" onClick={retryDoc}>
          <IconRefresh size={16} /> Try again
        </button>
      </div>
    );
  } else if (doc && userId) {
    mainContent = (
      <DocumentEditor
        key={`${doc.id}:${userId}:${editorNonce}`}
        ref={editorRef}
        doc={doc}
        userId={userId}
        historyOpen={historyOpen}
        onHistoryOpenChange={setHistoryOpen}
        onSaved={handleDocSaved}
        onSharesChange={handleSharesChange}
        onRestoreVersion={handleRestoreVersion}
      />
    );
  } else {
    mainContent = (
      <div className="state-panel">
        <span className="state-panel__icon" aria-hidden="true">
          <IconDocument size={40} />
        </span>
        <h1 className="state-panel__title">No document open</h1>
        <p className="state-panel__text">
          Pick a document from the sidebar, create a new one, or upload a .txt, .md or .docx file
          (up to 10 MB).
        </p>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => void handleCreate()}
          disabled={!userId || creating}
        >
          {creating ? (
            <span className="spinner spinner--sm" aria-hidden="true" />
          ) : (
            <IconPlus size={18} />
          )}
          {creating ? 'Creating…' : 'New document'}
        </button>
        <p className="state-panel__hint">Your edits save automatically as you type.</p>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <Sidebar
        users={users}
        usersLoading={usersLoading}
        userId={userId}
        onSwitchUser={(nextUserId) => void handleSwitchUser(nextUserId)}
        lists={lists}
        listsLoading={listsLoading}
        listsError={listsError}
        onRetryLists={retryLists}
        activeId={docId}
        onOpen={(id) => void handleOpen(id)}
        onCreate={() => void handleCreate()}
        onUpload={(file) => void handleUpload(file)}
        onDelete={(summary) => void handleDelete(summary)}
        creating={creating}
        uploading={uploading}
      />

      <main className="main-pane" aria-label="Editor">
        {mainContent}
      </main>

      <div className="toast-region">
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className={`toast toast--${toast.kind}`}
            role={toast.kind === 'error' ? 'alert' : 'status'}
          >
            <span className="toast__message">{toast.message}</span>
            <button
              type="button"
              className="toast__close"
              aria-label="Dismiss notification"
              onClick={() => dismissToast(toast.id)}
            >
              <IconClose size={16} />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}
