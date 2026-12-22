/**
 * Defense-in-depth sanitizer for snapshot HTML returned by the API.
 *
 * The server already sanitizes stored content. This second pass runs in the
 * browser before the preview is injected, so even an unexpectedly unsafe
 * payload (scripts, event handlers, javascript: URLs, embedded frames, ...)
 * cannot execute or navigate the app. Formatting produced by the editor
 * (headings, lists, tables, links, inline styles-free markup) is preserved.
 */

/** Tags whose entire subtree is dropped. */
const REMOVE_WITH_CONTENT = new Set([
  'script',
  'style',
  'iframe',
  'frame',
  'frameset',
  'object',
  'embed',
  'applet',
  'noscript',
  'template',
  'svg',
  'math',
  'form',
  'input',
  'button',
  'select',
  'option',
  'textarea',
  'link',
  'meta',
  'base',
  'audio',
  'video',
  'source',
  'track',
  'canvas',
]);

/** Tags allowed to reach the preview. Anything else is unwrapped. */
const ALLOWED_TAGS = new Set([
  'p',
  'h1',
  'h2',
  'h3',
  'h4',
  'h5',
  'h6',
  'ul',
  'ol',
  'li',
  'table',
  'thead',
  'tbody',
  'tfoot',
  'tr',
  'th',
  'td',
  'a',
  'strong',
  'b',
  'em',
  'i',
  'u',
  's',
  'strike',
  'blockquote',
  'pre',
  'code',
  'br',
  'hr',
  'div',
  'span',
  'img',
]);

/** Attributes allowed per tag. Everything else (style, class, on*, ...) is removed. */
const ALLOWED_ATTRIBUTES: Record<string, readonly string[]> = {
  a: ['href', 'title'],
  img: ['src', 'alt', 'title', 'width', 'height'],
  ol: ['start'],
  td: ['colspan', 'rowspan'],
  th: ['colspan', 'rowspan'],
};

/** Only these URL schemes may reach the preview. Relative URLs are allowed. */
const SAFE_SCHEMES = new Set(['http', 'https', 'mailto', 'tel']);

function isSafeUrl(value: string): boolean {
  // Browsers ignore leading/trailing control characters and whitespace, and
  // some strip embedded ASCII whitespace from the scheme, so normalize first.
  const trimmed = value.trim().replace(/[\u0000-\u0020]+/g, '');
  if (!trimmed) return false;
  if (trimmed.startsWith('#')) return true;
  // Protocol-relative URLs ("//host") are only safe with http(s).
  if (trimmed.startsWith('//')) return false;
  const schemeMatch = /^([a-z][a-z0-9+.-]*):/i.exec(trimmed);
  if (!schemeMatch) return true; // Relative path, query or fragment.
  return SAFE_SCHEMES.has(schemeMatch[1].toLowerCase());
}

function sanitizeChildren(parent: ParentNode): void {
  for (const node of Array.from(parent.childNodes)) {
    if (node.nodeType === Node.TEXT_NODE) continue;
    if (node.nodeType !== Node.ELEMENT_NODE) {
      node.parentNode?.removeChild(node); // comments, processing instructions, ...
      continue;
    }

    const element = node as Element;
    const tag = element.tagName.toLowerCase();

    if (REMOVE_WITH_CONTENT.has(tag)) {
      element.remove();
      continue;
    }

    // Sanitize descendants first so unwrapping can only move safe nodes.
    sanitizeChildren(element);

    if (!ALLOWED_TAGS.has(tag)) {
      const container = element.parentNode;
      if (container) {
        while (element.firstChild) container.insertBefore(element.firstChild, element);
      }
      element.remove();
      continue;
    }

    const allowedAttributes = ALLOWED_ATTRIBUTES[tag] ?? [];
    for (const attribute of Array.from(element.attributes)) {
      const name = attribute.name.toLowerCase();
      if (!allowedAttributes.includes(name)) {
        element.removeAttribute(attribute.name);
        continue;
      }
      if ((name === 'href' || name === 'src') && !isSafeUrl(attribute.value)) {
        element.removeAttribute(attribute.name);
      }
    }

    if (tag === 'a') {
      // Snapshot links must never navigate the app itself.
      element.setAttribute('target', '_blank');
      element.setAttribute('rel', 'noopener noreferrer nofollow');
    }
    if (tag === 'img') {
      element.setAttribute('loading', 'lazy');
      element.setAttribute('referrerpolicy', 'no-referrer');
    }
  }
}

/** Return sanitized HTML suitable for `dangerouslySetInnerHTML`. */
export function sanitizeHtml(html: string): string {
  if (!html) return '';
  // DOMParser parses inertly: scripts are never executed and images are not
  // fetched while the document is detached.
  const parsed = new DOMParser().parseFromString(`<!doctype html><html><body>${html}</body></html>`, 'text/html');
  sanitizeChildren(parsed.body);
  return parsed.body.innerHTML;
}
