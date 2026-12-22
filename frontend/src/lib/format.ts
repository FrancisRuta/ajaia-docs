/** Small formatting helpers shared by the sidebar and editor. */

/**
 * Parse an ISO timestamp. Timestamps without an explicit offset are treated as
 * UTC, since the API stores UTC.
 */
function parseTimestamp(value: string): Date | null {
  if (!value) return null;
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value);
  const date = new Date(hasZone ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

/** Human-friendly "last updated" label, e.g. "just now" or "3 min ago". */
export function formatUpdated(value: string): string {
  const date = parseTimestamp(value);
  if (!date) return '';
  const elapsedMs = Date.now() - date.getTime();
  if (elapsedMs < 45_000) return 'just now';
  if (elapsedMs < 3_600_000) {
    const minutes = Math.max(1, Math.round(elapsedMs / 60_000));
    return `${minutes} min ago`;
  }
  if (elapsedMs < 86_400_000) {
    const hours = Math.round(elapsedMs / 3_600_000);
    return `${hours} hr ago`;
  }
  const sameYear = date.getFullYear() === new Date().getFullYear();
  return date.toLocaleDateString(undefined, {
    month: 'short',
    day: 'numeric',
    ...(sameYear ? {} : { year: 'numeric' }),
  });
}

/** Full "last updated" label shown in the editor header. */
export function formatUpdatedFull(value: string): string {
  const date = parseTimestamp(value);
  if (!date) return '';
  const relative = formatUpdated(value);
  const absolute = date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
  return relative ? `${relative} (${absolute})` : absolute;
}

/** Initials for an avatar bubble. */
export function initialsFor(name: string, email: string): string {
  const source = (name || email || '?').trim();
  const parts = source.split(/[\s._-]+/).filter(Boolean);
  if (parts.length === 0) return '?';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

/** Strip the extension from an uploaded file name to propose a document title. */
export function titleFromFilename(filename: string): string {
  return filename.replace(/\.(txt|md)$/i, '').trim();
}
