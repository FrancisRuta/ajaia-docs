import {
  forwardRef,
  useCallback,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from 'react';
import { errorMessage, updateDocument } from '../api';
import { formatUpdatedFull } from '../lib/format';
import type { DocumentDetail, DocumentPatch, Share } from '../types';
import { IconCheck, IconShare } from './icons';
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
}

interface DocumentEditorProps {
  doc: DocumentDetail;
  userId: string;
  /** Called after each successful PATCH so the app can refresh metadata and lists. */
  onSaved: (detail: DocumentDetail) => void;
  /** Called after sharing changes return from the API. */
  onSharesChange: (shares: Share[]) => void;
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
  function DocumentEditor({ doc, userId, onSaved, onSharesChange }, ref) {
    const canEdit = doc.access !== 'read';
    const isOwner = doc.access === 'owner';

    const [title, setTitle] = useState(doc.title);
    const [status, setStatus] = useState<SaveStatus>('saved');
    const [saveError, setSaveError] = useState<string | null>(null);
    const [shareOpen, setShareOpen] = useState(false);
    const [toolbarState, setToolbarState] = useState<ToolbarState>(EMPTY_TOOLBAR_STATE);

    const contentRef = useRef<HTMLDivElement>(null);
    const titleRef = useRef(doc.title);
    const canEditRef = useRef(canEdit);
    const docIdRef = useRef(doc.id);
    const userIdRef = useRef(userId);
    const onSavedRef = useRef(onSaved);
    const mountedRef = useRef(true);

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
      if (!canEditRef.current) return;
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

    useImperativeHandle(ref, () => ({ flush }), []);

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
              readOnly={!canEdit}
              maxLength={200}
              placeholder={DEFAULT_TITLE}
              aria-label="Document title"
              autoComplete="off"
              spellCheck={canEdit}
            />
            <div className="editor-header__actions">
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
              {canEdit && (
                <button
                  type="button"
                  className="btn btn--primary"
                  title="Save (Ctrl+S)"
                  onClick={handleManualSave}
                  disabled={status === 'saving'}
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
        </header>

        <div className="editor-toolbar-row">
          <Toolbar
            disabled={!canEdit}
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
          className={canEdit ? 'editor-content' : 'editor-content is-readonly'}
          contentEditable={canEdit}
          suppressContentEditableWarning
          role="textbox"
          aria-multiline="true"
          aria-label="Document content"
          aria-readonly={!canEdit}
          tabIndex={0}
          spellCheck={canEdit}
          data-placeholder={canEdit ? 'Start typing…' : undefined}
          onInput={handleContentInput}
          onKeyUp={refreshToolbarState}
          onMouseUp={refreshToolbarState}
          onBlur={captureEditorSelection}
        />
      </article>
    );
  },
);
