import { useState } from "react";
import { createTransfer, revokeTransfer } from "./transferApi";
import type { TransferCreated, TransferSource } from "./transferApi";

interface TransferDialogProps {
  sources: TransferSource[];
  onClose: () => void;
}

function sizeLabel(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

export default function TransferDialog({ sources, onClose }: TransferDialogProps) {
  const [selected, setSelected] = useState(() => new Set(sources.map((_, index) => index)));
  const [transfer, setTransfer] = useState<TransferCreated | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  async function makeTransfer() {
    const files = sources.filter((_, index) => selected.has(index));
    if (!files.length || busy) return;
    setBusy(true);
    setError(null);
    try {
      setTransfer(await createTransfer(files));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Filo could not create the transfer.");
    } finally {
      setBusy(false);
    }
  }

  async function copyLink() {
    if (!transfer) return;
    try {
      await navigator.clipboard.writeText(transfer.share_url);
      setCopied(true);
    } catch {
      setError("Copy is unavailable here. Select and copy the link below.");
    }
  }

  async function revoke() {
    if (!transfer || busy) return;
    setBusy(true);
    try {
      await revokeTransfer(transfer.share_url);
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Filo could not revoke the transfer.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="dialog-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section className="transfer-dialog" role="dialog" aria-modal="true" aria-labelledby="transfer-title">
        <button className="dialog-close" type="button" onClick={onClose} aria-label="Close transfer dialog">×</button>
        <p className="dialog-kicker">Cross-device sharing</p>
        <h2 id="transfer-title">{transfer ? "Your transfer is ready" : "Share files securely"}</h2>
        {!transfer ? (
          <>
            <p className="dialog-copy">Choose which files to include. Anyone with the link can download them until it expires or you revoke it.</p>
            <div className="transfer-source-list">
              {sources.map((source, index) => (
                <label className="transfer-source" key={`${source.kind}-${source.file_id}`}>
                  <input
                    type="checkbox"
                    checked={selected.has(index)}
                    onChange={(event) => setSelected((current) => {
                      const next = new Set(current);
                      if (event.target.checked) next.add(index); else next.delete(index);
                      return next;
                    })}
                  />
                  <span><strong>{source.filename}</strong><small>{source.content_type} · {sizeLabel(source.size_bytes)}</small></span>
                </label>
              ))}
            </div>
            {error && <p className="transfer-error" role="alert">{error}</p>}
            <button className="dialog-primary" type="button" onClick={() => void makeTransfer()} disabled={!selected.size || busy}>
              {busy ? "Creating link…" : "Create transfer link"}
            </button>
          </>
        ) : (
          <>
            <p className="dialog-copy">Scan this code on the receiving device, or copy the link. The link expires {new Date(transfer.expires_at).toLocaleString()}.</p>
            <img className="transfer-qr" src={transfer.qr_code_data_url} alt="QR code for the file transfer" />
            <label className="share-link-label" htmlFor="share-link">Share link</label>
            <input className="share-link-input" id="share-link" value={transfer.share_url} readOnly onFocus={(event) => event.currentTarget.select()} />
            <div className="dialog-actions">
              <button className="dialog-primary" type="button" onClick={() => void copyLink()}>{copied ? "Copied" : "Copy link"}</button>
              <button className="dialog-secondary" type="button" onClick={() => void revoke()} disabled={busy}>Revoke</button>
            </div>
            <p className="transfer-file-count">{transfer.files.length} {transfer.files.length === 1 ? "file" : "files"} included</p>
            {error && <p className="transfer-error" role="alert">{error}</p>}
          </>
        )}
      </section>
    </div>
  );
}
