import type { MouseEvent } from 'react';
import { IconBulletList, IconNumberList } from './icons';

export type BlockTag = 'p' | 'h1' | 'h2' | 'h3';

export interface ToolbarState {
  bold: boolean;
  italic: boolean;
  underline: boolean;
  unorderedList: boolean;
  orderedList: boolean;
  block: BlockTag;
}

export const EMPTY_TOOLBAR_STATE: ToolbarState = {
  bold: false,
  italic: false,
  underline: false,
  unorderedList: false,
  orderedList: false,
  block: 'p',
};

interface ToolbarProps {
  disabled: boolean;
  state: ToolbarState;
  /** Run a boolean/stateful execCommand such as "bold" or "insertUnorderedList". */
  onFormat: (command: string) => void;
  /** Apply a block-level style ("p" | "h1" | "h2" | "h3"). */
  onBlockChange: (tag: BlockTag) => void;
  /** Called when the block-style select is about to take focus so the editor selection can be preserved. */
  onBlockInteractionStart: () => void;
}

function preventFocusLoss(event: MouseEvent<HTMLButtonElement>) {
  // Keep the contentEditable selection when a toolbar button is pressed.
  event.preventDefault();
}

function buttonClass(active: boolean): string {
  return active ? 'toolbar__btn is-active' : 'toolbar__btn';
}

export function Toolbar({
  disabled,
  state,
  onFormat,
  onBlockChange,
  onBlockInteractionStart,
}: ToolbarProps) {
  return (
    <div
      className="toolbar"
      role="toolbar"
      aria-label="Formatting options"
      aria-disabled={disabled || undefined}
    >
      <button
        type="button"
        className={buttonClass(state.bold)}
        aria-label="Bold"
        aria-pressed={state.bold}
        title="Bold (Ctrl+B)"
        disabled={disabled}
        onMouseDown={preventFocusLoss}
        onClick={() => onFormat('bold')}
      >
        <span className="toolbar__glyph toolbar__glyph--bold" aria-hidden="true">
          B
        </span>
      </button>
      <button
        type="button"
        className={buttonClass(state.italic)}
        aria-label="Italic"
        aria-pressed={state.italic}
        title="Italic (Ctrl+I)"
        disabled={disabled}
        onMouseDown={preventFocusLoss}
        onClick={() => onFormat('italic')}
      >
        <span className="toolbar__glyph toolbar__glyph--italic" aria-hidden="true">
          I
        </span>
      </button>
      <button
        type="button"
        className={buttonClass(state.underline)}
        aria-label="Underline"
        aria-pressed={state.underline}
        title="Underline (Ctrl+U)"
        disabled={disabled}
        onMouseDown={preventFocusLoss}
        onClick={() => onFormat('underline')}
      >
        <span className="toolbar__glyph toolbar__glyph--underline" aria-hidden="true">
          U
        </span>
      </button>

      <span className="toolbar__divider" aria-hidden="true" />

      <label className="sr-only" htmlFor="toolbar-block-style">
        Text style
      </label>
      <select
        id="toolbar-block-style"
        className="toolbar__select"
        title="Text style"
        value={state.block}
        disabled={disabled}
        onMouseDown={onBlockInteractionStart}
        onFocus={onBlockInteractionStart}
        onChange={(event) => onBlockChange(event.target.value as BlockTag)}
      >
        <option value="p">Paragraph</option>
        <option value="h1">Heading 1</option>
        <option value="h2">Heading 2</option>
        <option value="h3">Heading 3</option>
      </select>

      <span className="toolbar__divider" aria-hidden="true" />

      <button
        type="button"
        className={buttonClass(state.unorderedList)}
        aria-label="Bulleted list"
        aria-pressed={state.unorderedList}
        title="Bulleted list"
        disabled={disabled}
        onMouseDown={preventFocusLoss}
        onClick={() => onFormat('insertUnorderedList')}
      >
        <IconBulletList />
      </button>
      <button
        type="button"
        className={buttonClass(state.orderedList)}
        aria-label="Numbered list"
        aria-pressed={state.orderedList}
        title="Numbered list"
        disabled={disabled}
        onMouseDown={preventFocusLoss}
        onClick={() => onFormat('insertOrderedList')}
      >
        <IconNumberList />
      </button>
    </div>
  );
}
