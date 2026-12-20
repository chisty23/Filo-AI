import { useRef, useState } from "react";
import { formatFileSize } from "./uploadsApi";

interface ChatComposerProps {
  isResponding: boolean;
  onSend: (
    message: string,
    files: File[],
    onProgress: (progress: number) => void,
  ) => Promise<boolean>;
}

function fileKey(file: File): string {
  return `${file.name}:${file.size}:${file.lastModified}`;
}

export default function ChatComposer({ isResponding, onSend }: ChatComposerProps) {
  const [draft, setDraft] = useState("");
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [isSending, setIsSending] = useState(false);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const busy = isResponding || isSending;
  const canSend = Boolean(draft.trim()) || selectedFiles.length > 0;

  function addFiles(fileList: FileList | null) {
    if (!fileList) return;
    const incoming = Array.from(fileList);
    setSelectedFiles((current) => {
      const existingKeys = new Set(current.map(fileKey));
      return [...current, ...incoming.filter((file) => !existingKeys.has(fileKey(file)))];
    });
    setUploadError(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  function removeFile(key: string) {
    setSelectedFiles((current) => current.filter((file) => fileKey(file) !== key));
    setUploadError(null);
  }

  async function submitMessage() {
    if (busy || !canSend) return;
    setIsSending(true);
    setUploadError(null);
    setUploadProgress(selectedFiles.length ? 0 : null);

    try {
      const sent = await onSend(draft, selectedFiles, setUploadProgress);
      if (!sent) return;
      setDraft("");
      setSelectedFiles([]);
      setUploadProgress(null);
      if (inputRef.current) inputRef.current.style.height = "auto";
    } catch (error) {
      setUploadError(error instanceof Error ? error.message : "The upload could not be completed.");
      setUploadProgress(null);
    } finally {
      setIsSending(false);
    }
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submitMessage();
    }
  }

  function handleChange(event: React.ChangeEvent<HTMLTextAreaElement>) {
    setDraft(event.target.value);
    event.target.style.height = "auto";
    event.target.style.height = `${Math.min(event.target.scrollHeight, 144)}px`;
  }

  return (
    <div className="composer-wrap">
      {selectedFiles.length > 0 && (
        <div className="attachment-list" aria-label="Selected files">
          {selectedFiles.map((file) => {
            const key = fileKey(file);
            return (
              <div className="attachment-card" key={key}>
                <span className="attachment-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24"><path d="M7 3.75h7l4 4v12.5H7zM14 3.75v4h4M9.5 12h6m-6 3.5h6" /></svg>
                </span>
                <span className="attachment-details">
                  <span className="attachment-name" title={file.name}>{file.name}</span>
                  <span className="attachment-meta">{formatFileSize(file.size)} · {file.type || "Type not provided"}</span>
                </span>
                <button
                  className="remove-file-button"
                  type="button"
                  onClick={() => removeFile(key)}
                  disabled={busy}
                  aria-label={`Remove ${file.name}`}
                  title={`Remove ${file.name}`}
                >
                  <svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 6 8 8m0-8-8 8" /></svg>
                </button>
              </div>
            );
          })}
        </div>
      )}
      {uploadProgress !== null && (
        <div className="upload-status" role="status">
          <span>Uploading files</span>
          <progress value={uploadProgress} max={100} aria-label={`Upload progress ${uploadProgress}%`} />
          <span>{uploadProgress}%</span>
        </div>
      )}
      {uploadError && <p className="upload-error" role="alert">{uploadError}</p>}

      <div className="composer">
        <input
          ref={fileInputRef}
          className="visually-hidden"
          type="file"
          multiple
          accept=".txt,.md,.csv,.json,.pdf,.png,.jpg,.jpeg,.gif,.webp"
          onChange={(event) => addFiles(event.target.files)}
          tabIndex={-1}
          aria-hidden="true"
        />
        <button
          className="attach-button"
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={busy}
          aria-label="Attach files"
          title="Attach files"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14" /></svg>
        </button>
        <textarea
          ref={inputRef}
          value={draft}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          placeholder="Ask Filo anything…"
          aria-label="Message Filo"
          rows={1}
          maxLength={4000}
          disabled={busy}
        />
        <button
          className="send-button"
          type="button"
          onClick={() => void submitMessage()}
          disabled={!canSend || busy}
          aria-label="Send message"
          title="Send message"
        >
          <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 19V5m-6 6 6-6 6 6" /></svg>
        </button>
      </div>
      <p className="composer-hint">{selectedFiles.length ? "Files upload when you send · " : ""}Enter to send · Shift + Enter for a new line</p>
    </div>
  );
}
