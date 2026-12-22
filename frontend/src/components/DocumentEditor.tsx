import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from 'react';
import { errorMessage, exportDocumentPdf, updateDocument } from '../api';
import { formatUpdatedFull, pdfFilename } from '../lib/format';
import type { DocumentDetail, DocumentPatch, Share } from '../types';
import { IconCheck, IconDownload, IconHistory, IconShare } from './icons';
import { HistoryPanel } from './HistoryPanel';
import { SharePanel } from './SharePanel';
import {
  type BlockTag,
  EMPTY_TOOLBAR_STATE,
  Toolbar,
  type ToolbarState,
} from './Toolbar';

export interface EditorHandle {
  /**
   * Save any pending changes (including edits made while a save is in flight)
   * and resolve to `true` when nothing is left unsaved. Resolves to `false`
   * when a save failed, so callers can avoid switching away from dirty state.
   */
  flush: () => Promise<boolean>;
  /**
   * Pause autosave and treat the current draft as acknowledged. Used while a
   * version restore is in flight so no stale save can overwrite the restored
   * content. Pair with `resume` when the restore fails.
   */
  suspend: () => void;
  /** Re-enable autosave after a failed restore and save edits made meanwhile. */
  resume: () => void;
}

interface DocumentEditorProps {
  doc: DocumentDetail;
  userId: string;
  /** Whether the version history panel is open (owned by the app so it survives remounts). */
  historyOpen: boolean;
  onHistoryOpenChange: (open: boolean) => void;
  /** Called after each successful PATCH so the app can refresh metadata and lists. */
  onSaved: (detail: DocumentDetail) => void;
  /** Called after sharing changes return from the API. */
  onSharesChange: (shares: Share[]) => void;
  /**
   * Restore a snapshot as the current document. The app flushes pending edits,
   * calls the API, applies the returned document and remounts the editor.
   * Rejects with an error when the restore fails.
   */
  onRestoreVersion: (versionId: string) => Promise<void>;
}

type SaveStatus = 'saved' | 'unsaved' | 'saving' | 'error';
type SaveMode = 'auto' | 'manual' | 'flush';

const AUTOSAVE_DELAY_MS = 800;
const DEFAULT_TITLE = 'Untitled document';

function toolbarStatesEqual(a: ToolbarState, b: ToolbarState): boolean {
  return (
    a.bold === b.bold &&
    a.italic === b.italic &&
    a.underline === b.underline &&
    a.unorderedList === b.unorderedList &&
    a.orderedList === b.orderedList &&
    a.block === b.block
  );
}

function accessLabel(access: DocumentDetail['access']): string {
  if (access === 'owner') return 'Owner';
  if (access === 'write') return 'Can edit';
  return 'View only';
}

/**
 * The document editor. Mounted with a key that changes whenever a document is
 * loaded, so the contentEditable surface is initialised exactly once per load
 * (its innerHTML is never rewritten on keystrokes or save responses).
 */
export const DocumentEditor = forwardRef<EditorHandle, DocumentEditorProps>(
  function DocumentEditor(
    {
      doc,
      userId,
      historyOpen,
      onHistoryOpenChange,
      onSaved,
      onSharesChange,
      onRestoreVersion,
    },
    ref,
  ) {
    const canEdit = doc.access !== 'read';
    const isOwner = doc.access === 'owner';

    const [title, setTitle] = useState(doc.title);
    const [status, setStatus] = useState<SaveStatus>('saved');
    const [saveError, setSaveError] = useState<string | null>(null);
    const [shareOpen, setShareOpen] = useState(false);
    const [toolbarState, setToolbarState] = useState<ToolbarState>(EMPTY_TOOLBAR_STATE);
    const [restoring, setRestoring] = useState(false);
    const [exportingPdf, setExportingPdf] = useState(false);
    const [exportError, setExportError] = useState<string | null>(null);

    const contentRef = useRef<HTMLDivElement>(null);
    const titleRef = useRef(doc.title);
    const canEditRef = useRef(canEdit);
    const docIdRef = useRef(doc.id);
    const userIdRef = useRef(userId);
    const onSavedRef = useRef(onSaved);
    const mountedRef = useRef(true);
    const suspendedRef = useRef(false);
    const restoringRef = useRef(false);
    const exportingPdfRef = useRef(false);

    // Draft tracking: a revision counter lets stale save responses be ignored.
    const revisionRef = useRef(0);
    const savedRevisionRef = useRef(0);
    const timerRef = useRef<number | null>(null);
    const inFlightRef = useRef<Promise<boolean> | null>(null);
    const savedRangeRef = useRef<Range | null>(null);

    // Keep refs pointing at the latest props for long-lived handlers.
    canEditRef.current = canEdit;
    userIdRef.current = userId;
    onSavedRef.current = onSaved;

    function isDirty(): boolean {
      return revisionRef.current !== savedRevisionRef.current;
    }

    function clearTimer(): void {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
        timerRef.current = null;
      }
    }

    function scheduleAutosave(): void {
      if (!canEditRef.current || suspendedRef.current) return;
      clearTimer();
      timerRef.current = window.setTimeout(() => {
        timerRef.current = null;
        void saveNow('auto');
      }, AUTOSAVE_DELAY_MS);
    }

    /**
     * Save the latest local draft. Overlapping calls coalesce around the
     * in-flight request, and manual/flush callers keep going until every edit
     * has been acknowledged. A save response never writes back into the DOM.
     */
    async function saveNow(mode: SaveMode): Promise<boolean> {
      if (!canEditRef.current) return true;
      if (suspendedRef.current) return true;
      if (mode !== 'auto') clearTimer();

      if (inFlightRef.current) {
        const inFlightSaved = await inFlightRef.current.catch(() => false);
        if (!inFlightSaved) return false;
        if (mode === 'auto') return !isDirty();
        if (isDirty()) return saveNow(mode);
        return true;
      }

      if (!isDirty()) return true;

      const revision = revisionRef.current;
      const typedTitle = titleRef.current;
      const payload: DocumentPatch = {
        title: typedTitle.trim() || DEFAULT_TITLE,
        content: contentRef.current ? contentRef.current.innerHTML : '',
      };

      if (mountedRef.current) {
        setStatus('saving');
        setSaveError(null);
      }

      const task = (async (): Promise<boolean> => {
        try {
          const detail = await updateDocument(userIdRef.current, docIdRef.current, payload);
          savedRevisionRef.current = revision;
          if (!mountedRef.current) return true;

          // Adopt the server's canonical title only if the user hasn't typed since.
          if (titleRef.current === typedTitle && detail.title !== titleRef.current) {
            titleRef.current = detail.title;
            setTitle(detail.title);
          }
          onSavedRef.current(detail);

          if (isDirty()) {
            // Newer edits arrived while this request was in flight.
            setStatus('unsaved');
            scheduleAutosave();
          } else {
            setStatus('saved');
            setSaveError(null);
          }
          return true;
        } catch (error) {
          if (mountedRef.current) {
            setSaveError(errorMessage(error));
            setStatus('error');
          }
          return false;
        }
      })();

      inFlightRef.current = task;
      let saved = false;
      try {
        saved = await task;
      } finally {
        if (inFlightRef.current === task) inFlightRef.current = null;
      }

      if (!saved) return false;
      if (mode !== 'auto' && isDirty()) return saveNow(mode);
      return !isDirty();
    }

    async function flush(): Promise<boolean> {
      if (!canEditRef.current) return true;
      clearTimer();
      return saveNow('flush');
    }

    /**
     * Stop the autosave loop while a restore is in flight. The caller flushes
     * first, so marking the current revision as saved leaves nothing pending;
     * any save that was already in flight has completed by then.
     */
    function suspend(): void {
      suspendedRef.current = true;
      clearTimer();
      savedRevisionRef.current = revisionRef.current;
      if (mountedRef.current) {
        setStatus('saved');
        setSaveError(null);
      }
    }

    /** Undo `suspend` after a failed restore and resume saving local edits. */
    function resume(): void {
      if (!suspendedRef.current) return;
      suspendedRef.current = false;
      if (isDirty()) {
        if (mountedRef.current) setStatus('unsaved');
        scheduleAutosave();
      }
    }

    function markDirty(): void {
      revisionRef.current += 1;
      setStatus('unsaved');
      scheduleAutosave();
    }

    function handleTitleChange(value: string): void {
      if (!canEditRef.current) return;
      titleRef.current = value;
      setTitle(value);
      markDirty();
    }

    function handleContentInput(): void {
      if (!canEditRef.current) return;
      markDirty();
    }

    // Initialise the editable surface exactly once for this mounted document.
    useEffect(() => {
      if (contentRef.current) {
        contentRef.current.innerHTML = doc.content || '';
      }
      try {
        // Produce semantic tags (<b>, <i>, ...) instead of inline CSS styles.
        document.execCommand('styleWithCSS', false, 'false');
      } catch {
        // styleWithCSS is not available in every browser; formatting still works.
      }
    }, []);

    useEffect(() => {
      mountedRef.current = true;
      return () => {
        mountedRef.current = false;
        clearTimer();
      };
    }, []);

    useEffect(() => {
      function handleBeforeUnload(event: BeforeUnloadEvent): void {
        if (isDirty() || inFlightRef.current) {
          event.preventDefault();
          event.returnValue = '';
        }
      }
      window.addEventListener('beforeunload', handleBeforeUnload);
      return () => window.removeEventListener('beforeunload', handleBeforeUnload);
    }, []);

    useEffect(() => {
      function handleKeyDown(event: KeyboardEvent): void {
        if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === 's') {
          event.preventDefault();
          if (canEditRef.current) void saveNow('manual');
        }
      }
      window.addEventListener('keydown', handleKeyDown);
      return () => window.removeEventListener('keydown', handleKeyDown);
    }, []);

    useImperativeHandle(ref, () => ({ flush, suspend, resume }), []);

    /* ------------------------------ formatting ----------------------------- */

    function captureEditorSelection(): void {
      const editor = contentRef.current;
      const selection = window.getSelection();
      if (!editor || !selection || selection.rangeCount === 0) return;
      const range = selection.getRangeAt(0);
      if (editor.contains(range.commonAncestorContainer)) {
        savedRangeRef.current = range.cloneRange();
      }
    }

    function restoreEditorSelection(): void {
      const editor = contentRef.current;
      if (!editor) return;
      editor.focus();
      const range = savedRangeRef.current;
      const selection = window.getSelection();
      if (!range || !selection) return;
      if (!editor.contains(range.commonAncestorContainer)) return;
      try {
        selection.removeAllRanges();
        selection.addRange(range);
      } catch {
        // The saved range may reference removed nodes; focus alone is enough.
      }
    }

    const readToolbarState = useCallback((): ToolbarState => {
      const editor = contentRef.current;
      const selection = window.getSelection();
      if (!editor || !selection || selection.rangeCount === 0) return EMPTY_TOOLBAR_STATE;
      const anchor = selection.anchorNode;
      if (!anchor || !editor.contains(anchor)) return EMPTY_TOOLBAR_STATE;

      const queryState = (command: string): boolean => {
        try {
          return document.queryCommandState(command);
        } catch {
          return false;
        }
      };

      let block = '';
      try {
        block = String(document.queryCommandValue('formatBlock') || '').toLowerCase();
      } catch {
        // queryCommandValue can throw in some browsers.
      }
      block = block.replace(/[<>]/g, '');
      const normalizedBlock: BlockTag =
        block === 'h1' || block === 'h2' || block === 'h3' ? block : 'p';

      return {
        bold: queryState('bold'),
        italic: queryState('italic'),
        underline: queryState('underline'),
        unorderedList: queryState('insertUnorderedList'),
        orderedList: queryState('insertOrderedList'),
        block: normalizedBlock,
      };
    }, []);

    const refreshToolbarState = useCallback((): void => {
      setToolbarState((previous) => {
        const next = readToolbarState();
        return toolbarStatesEqual(previous, next) ? previous : next;
      });
    }, [readToolbarState]);

    useEffect(() => {
      document.addEventListener('selectionchange', refreshToolbarState);
      return () => document.removeEventListener('selectionchange', refreshToolbarState);
    }, [refreshToolbarState]);

    function runCommand(command: string, value?: string): void {
      if (!canEditRef.current) return;
      const editor = contentRef.current;
      if (!editor) return;
      editor.focus();
      try {
        document.execCommand('styleWithCSS', false, 'false');
        document.execCommand(command, false, value);
      } catch {
        // Unsupported command: leave the document as it was.
      }
      markDirty();
      refreshToolbarState();
    }

    function handleFormat(command: string): void {
      runCommand(command);
    }

    function handleBlockChange(tag: BlockTag): void {
      restoreEditorSelection();
      runCommand('formatBlock', `<${tag}>`);
    }

    function handleManualSave(): void {
      void saveNow('manual');
    }

    /* -------------------------- history and export ------------------------- */

    async function handleRestoreFromHistory(versionId: string): Promise<void> {
      if (restoringRef.current) return;
      restoringRef.current = true;
      setRestoring(true);
      try {
        await onRestoreVersion(versionId);
      } finally {
        restoringRef.current = false;
        if (mountedRef.current) setRestoring(false);
      }
    }

    async function handleExportPdf(): Promise<void> {
      if (exportingPdfRef.current) return;
      exportingPdfRef.current = true;
      setExportingPdf(true);
      setExportError(null);
      try {
        const blob = await exportDocumentPdf(userIdRef.current, docIdRef.current);
        const url = URL.createObjectURL(blob);
        try {
          const link = document.createElement('a');
          link.href = url;
          link.download = pdfFilename(titleRef.current);
          link.rel = 'noopener';
          link.style.display = 'none';
          document.body.appendChild(link);
          link.click();
          link.remove();
        } finally {
          // Revoking too eagerly can cancel the download in some browsers.
          window.setTimeout(() => URL.revokeObjectURL(url), 1500);
        }
      } catch (error) {
        if (mountedRef.current) setExportError(errorMessage(error));
      } finally {
        exportingPdfRef.current = false;
        if (mountedRef.current) setExportingPdf(false);
      }
    }

    /* -------------------------------- render ------------------------------- */

    const ownerLine =
      doc.owner.id === userId ? 'Owned by you' : `Owned by ${doc.owner.name || doc.owner.email}`;

    let statusNode;
    if (status === 'saved') {
      statusNode = (
        <span className="save-status save-status--saved">
          <IconCheck size={15} /> Saved
        </span>
      );
    } else if (status === 'unsaved') {
      statusNode = <span className="save-status save-status--unsaved">Unsaved changes</span>;
    } else if (status === 'saving') {
      statusNode = (
        <span className="save-status save-status--saving">
          <span className="spinner spinner--sm" aria-hidden="true" /> Saving…
        </span>
      );
    } else {
      statusNode = (
        <span className="save-status save-status--error">
          <span>Save failed —</span>{' '}
          <button type="button" className="link-button" onClick={handleManualSave}>
            retry
          </button>
        </span>
      );
    }

    return (
      <article className="editor-card" aria-label="Document editor">
        <header className="editor-header">
          <div className="editor-header__title-row">
            <input
              type="text"
              className="doc-title-input"
              value={title}
              onChange={(event) => handleTitleChange(event.target.value)}
              readOnly={!canEdit || restoring}
              maxLength={200}
              placeholder={DEFAULT_TITLE}
              aria-label="Document title"
              autoComplete="off"
              spellCheck={canEdit && !restoring}
            />
            <div className="editor-header__actions">
              <button
                type="button"
                className={historyOpen ? 'btn btn--ghost is-active' : 'btn btn--ghost'}
                aria-expanded={historyOpen}
                aria-controls="history-panel"
                title="Version history"
                onClick={() => onHistoryOpenChange(!historyOpen)}
              >
                <IconHistory size={18} /> History
              </button>
              {isOwner && (
                <button
                  type="button"
                  className={shareOpen ? 'btn btn--ghost is-active' : 'btn btn--ghost'}
                  aria-expanded={shareOpen}
                  aria-controls="share-panel"
                  onClick={() => setShareOpen((open) => !open)}
                >
                  <IconShare size={18} /> Share
                </button>
              )}
              <button
                type="button"
                className="btn btn--outline"
                title="Export this document as a PDF"
                onClick={() => void handleExportPdf()}
                disabled={exportingPdf}
              >
                {exportingPdf ? (
                  <span className="spinner spinner--sm" aria-hidden="true" />
                ) : (
                  <IconDownload size={18} />
                )}
                {exportingPdf ? 'Exporting…' : 'Export PDF'}
              </button>
              {canEdit && (
                <button
                  type="button"
                  className="btn btn--primary"
                  title="Save (Ctrl+S)"
                  onClick={handleManualSave}
                  disabled={status === 'saving' || restoring}
                >
                  Save
                </button>
              )}
            </div>
          </div>

          <div className="editor-header__meta-row">
            <span className={`chip chip--${doc.access}`}>{accessLabel(doc.access)}</span>
            <span className="meta-text">{ownerLine}</span>
            <span className="meta-text">Updated {formatUpdatedFull(doc.updated_at)}</span>
            <span className="editor-header__spacer" />
            <span className="save-status-wrap" role="status" aria-live="polite">
              {statusNode}
            </span>
          </div>

          {isOwner && shareOpen && (
            <div id="share-panel" className="editor-header__share">
              <SharePanel
                docId={doc.id}
                userId={userId}
                shares={doc.shares}
                onSharesChange={onSharesChange}
                onClose={() => setShareOpen(false)}
              />
            </div>
          )}

          {historyOpen && (
            <div id="history-panel" className="editor-header__history">
              <HistoryPanel
                docId={doc.id}
                userId={userId}
                access={doc.access}
                onRestore={handleRestoreFromHistory}
                onClose={() => onHistoryOpenChange(false)}
              />
            </div>
          )}
        </header>

        <div className="editor-toolbar-row">
          <Toolbar
            disabled={!canEdit || restoring}
            state={toolbarState}
            onFormat={handleFormat}
            onBlockChange={handleBlockChange}
            onBlockInteractionStart={captureEditorSelection}
          />
          {!canEdit && <span className="toolbar-note">View only</span>}
          {canEdit && status !== 'saving' && (
            <span className="toolbar-note toolbar-note--hint">Changes save automatically</span>
          )}
        </div>

        {status === 'error' && (
          <div className="notice notice--error" role="alert">
            <div className="notice__body">
              <strong>Save failed.</strong>{' '}
              {saveError || 'Your changes could not be saved.'} Your latest edits are still here
              and have not been saved yet.
            </div>
            <button type="button" className="btn btn--small btn--outline" onClick={handleManualSave}>
              Retry
            </button>
          </div>
        )}

        {exportError && (
          <div className="notice notice--error" role="alert">
            <div className="notice__body">
              <strong>Export failed.</strong> {exportError}
            </div>
            <button
              type="button"
              className="btn btn--small btn--outline"
              onClick={() => setExportError(null)}
            >
              Dismiss
            </button>
          </div>
        )}

        {restoring && (
          <div className="notice notice--info" role="status">
            <div className="notice__body">
              <span className="spinner spinner--sm" aria-hidden="true" /> Restoring version…
            </div>
          </div>
        )}

        {doc.access === 'read' && (
          <div className="notice notice--info" role="note">
            <div className="notice__body">
              You have view-only access to this document. Editing, sharing and deleting are
              disabled.
            </div>
          </div>
        )}

        {doc.access === 'write' && (
          <div className="notice notice--info" role="note">
            <div className="notice__body">
              You can edit this document. Only its owner can share it or delete it.
            </div>
          </div>
        )}

        <div
          ref={contentRef}
          className={canEdit && !restoring ? 'editor-content' : 'editor-content is-readonly'}
          contentEditable={canEdit && !restoring}
          suppressContentEditableWarning
          role="textbox"
          aria-multiline="true"
          aria-label="Document content"
          aria-readonly={!canEdit || restoring}
          tabIndex={0}
          spellCheck={canEdit && !restoring}
          data-placeholder={canEdit && !restoring ? 'Start typing…' : undefined}
          onInput={handleContentInput}
          onKeyUp={refreshToolbarState}
          onMouseUp={refreshToolbarState}
          onBlur={captureEditorSelection}
        />
      </article>
    );
  },
);
