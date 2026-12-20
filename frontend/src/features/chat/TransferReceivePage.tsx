import { useEffect, useState } from "react";
import BrandMark from "../../components/BrandMark";
import { apiUrl } from "./apiUrl";
import { getTransfer } from "./transferApi";
import type { TransferFile } from "./transferApi";

interface TransferData {
  expires_at: string;
  files: TransferFile[];
}

function sizeLabel(size: number): string {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}

export default function TransferReceivePage({ token }: { token: string }) {
  const [transfer, setTransfer] = useState<TransferData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    void getTransfer(token).then((result) => {
      if (active) setTransfer(result);
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : "This transfer is unavailable or has expired.");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  return (
    <main className="receive-page">
      <header className="receive-header"><a className="wordmark" href="/"><BrandMark small /><span>filo</span></a><span>Secure file transfer</span></header>
      <section className="receive-card">
        <div className="receive-mark"><BrandMark /></div>
        {loading ? <p className="receive-state">Checking your transfer…</p> : error ? (
          <div className="receive-unavailable"><h1>Transfer unavailable</h1><p>{error}</p></div>
        ) : transfer ? (
          <>
            <p className="dialog-kicker">Files shared with you</p>
            <h1>Your files are ready</h1>
            <p className="receive-expiry">Available until {new Date(transfer.expires_at).toLocaleString()}</p>
            <div className="receive-file-list">
              {transfer.files.map((file) => (
                <a className="receive-file" href={apiUrl(file.download_url)} key={file.id}>
                  <span className="receive-file-icon" aria-hidden="true">↓</span>
                  <span><strong>{file.filename}</strong><small>{file.content_type} · {sizeLabel(file.size_bytes)}</small></span>
                  <span className="receive-download-label">Download</span>
                </a>
              ))}
            </div>
            {transfer.files.length > 1 && (
              <a className="receive-download-all" href={apiUrl(`/api/v1/transfers/${encodeURIComponent(token)}/download.zip`)}>Download all files</a>
            )}
            <p className="receive-footnote">This link only provides access to the files shown above. Downloads are limited.</p>
          </>
        ) : null}
      </section>
    </main>
  );
}
