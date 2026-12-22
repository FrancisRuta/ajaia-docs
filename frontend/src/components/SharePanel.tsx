import { useState, type FormEvent } from 'react';
import { errorMessage, revokeShare, shareDocument } from '../api';
import { initialsFor } from '../lib/format';
import type { Permission, Share } from '../types';
import { IconClose, IconTrash } from './icons';

interface SharePanelProps {
  docId: string;
  userId: string;
  shares: Share[];
  onSharesChange: (shares: Share[]) => void;
  onClose?: () => void;
}

/** Owner-only sharing panel: current shares with revoke buttons plus a grant form. */
export function SharePanel({
  docId,
  userId,
  shares,
  onSharesChange,
  onClose,
}: SharePanelProps) {
  const [email, setEmail] = useState('');
  const [permission, setPermission] = useState<Permission>('read');
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function handleGrant(event: FormEvent<HTMLFormElement>): Promise<void> {
    event.preventDefault();
    if (busy) return;
    const target = email.trim();
    if (!target) {
      setError('Enter the email address of the person you want to share with.');
      setNotice(null);
      return;
    }
    setBusy('grant');
    setError(null);
    setNotice(null);
    try {
      const updated = await shareDocument(userId, docId, target, permission);
      onSharesChange(updated);
      setEmail('');
      setNotice(`Access granted to ${target}.`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  async function handleRevoke(share: Share): Promise<void> {
    if (busy) return;
    setBusy(share.user.id);
    setError(null);
    setNotice(null);
    try {
      await revokeShare(userId, docId, share.user.id);
      onSharesChange(shares.filter((item) => item.user.id !== share.user.id));
      setNotice(`Access removed for ${share.user.name || share.user.email}.`);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="share-panel" aria-labelledby="share-panel-title">
      <div className="share-panel__head">
        <div>
          <h2 id="share-panel-title" className="share-panel__title">
            Share document
          </h2>
          <p className="share-panel__subtitle">
            Add people by email. “Can view” opens the document read-only; “Can edit” lets them
            change it.
          </p>
        </div>
        {onClose && (
          <button
            type="button"
            className="icon-button"
            aria-label="Close sharing panel"
            title="Close"
            onClick={onClose}
          >
            <IconClose size={18} />
          </button>
        )}
      </div>

      {shares.length === 0 ? (
        <p className="share-panel__empty">This document isn’t shared with anyone yet.</p>
      ) : (
        <ul className="share-list" aria-label="People with access">
          {shares.map((share) => (
            <li key={share.user.id} className="share-list__item">
              <span className="avatar" aria-hidden="true">
                {initialsFor(share.user.name, share.user.email)}
              </span>
              <span className="share-list__who">
                <span className="share-list__name">{share.user.name || share.user.email}</span>
                <span className="share-list__email">{share.user.email}</span>
              </span>
              <span className={`chip chip--${share.permission === 'write' ? 'write' : 'read'}`}>
                {share.permission === 'write' ? 'Can edit' : 'Can view'}
              </span>
              <button
                type="button"
                className="icon-button icon-button--danger"
                aria-label={`Remove access for ${share.user.name || share.user.email}`}
                title="Remove access"
                disabled={busy !== null}
                onClick={() => void handleRevoke(share)}
              >
                {busy === share.user.id ? (
                  <span className="spinner spinner--sm" aria-hidden="true" />
                ) : (
                  <IconTrash size={16} />
                )}
              </button>
            </li>
          ))}
        </ul>
      )}

      <form className="share-form" onSubmit={(event) => void handleGrant(event)} noValidate>
        <div className="share-form__fields">
          <div className="share-form__field share-form__field--grow">
            <label htmlFor="share-email-input">Email address</label>
            <input
              id="share-email-input"
              type="email"
              inputMode="email"
              autoComplete="email"
              placeholder="teammate@example.com"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              disabled={busy !== null}
              aria-describedby={error ? 'share-error' : undefined}
            />
          </div>
          <div className="share-form__field">
            <label htmlFor="share-permission-select">Permission</label>
            <select
              id="share-permission-select"
              value={permission}
              onChange={(event) => setPermission(event.target.value as Permission)}
              disabled={busy !== null}
            >
              <option value="read">Can view</option>
              <option value="write">Can edit</option>
            </select>
          </div>
          <button type="submit" className="btn btn--primary share-form__submit" disabled={busy !== null}>
            {busy === 'grant' ? 'Granting…' : 'Grant'}
          </button>
        </div>
        {error && (
          <p id="share-error" className="form-error" role="alert">
            {error}
          </p>
        )}
        {notice && !error && (
          <p className="form-success" role="status">
            {notice}
          </p>
        )}
      </form>
    </section>
  );
}
