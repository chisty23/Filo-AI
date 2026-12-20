import { useState } from "react";
import BrandMark from "../../components/BrandMark";
import TransferDialog from "./TransferDialog";
import MarkdownMessage from "./MarkdownMessage";
import type { TransferSource } from "./transferApi";
import type { ChatMessage } from "./types";
import { apiUrl } from "./apiUrl";

interface MessageBubbleProps {
  message: ChatMessage;
}

export default function MessageBubble({ message }: MessageBubbleProps) {
  const isAssistant = message.role === "assistant";
  const [showTransfer, setShowTransfer] = useState(false);
  const transferSources: TransferSource[] = [
    ...(message.attachments ?? []).map((file) => ({
      kind: "upload" as const,
      upload_id: message.uploadId ?? "",
      file_id: file.id,
      filename: file.filename,
      content_type: file.content_type,
      size_bytes: file.size_bytes,
    })),
    ...(message.generatedFiles ?? []).map((file) => ({
      kind: "generated" as const,
      file_id: file.id,
      filename: file.filename,
      content_type: file.content_type,
      size_bytes: file.size_bytes,
    })),
  ];

  return (
    <article className={`message-row message-row--${message.role}`}>
      {isAssistant && <BrandMark small />}
      <div className="message-content">
        {isAssistant && (
          <div className="message-meta">
            <span className="message-author">Filo</span>
          </div>
        )}
        <div className={`message-bubble message-bubble--${message.role}`}>
          {isAssistant ? <MarkdownMessage content={message.content} /> : <p>{message.content}</p>}
          {message.attachments && message.attachments.length > 0 && (
            <div className="message-attachments">
              {message.attachments.map((file) => (
                <div className="message-attachment" key={file.id}>
                  <span className="message-attachment-icon" aria-hidden="true">
                    <svg viewBox="0 0 24 24"><path d="M7 3.75h7l4 4v12.5H7zM14 3.75v4h4M9.5 12h6m-6 3.5h6" /></svg>
                  </span>
                  <span><strong>{file.filename}</strong><small>{file.content_type} · {file.size_bytes.toLocaleString()} bytes</small></span>
                </div>
              ))}
            </div>
          )}
          {message.generatedFiles && message.generatedFiles.length > 0 && (
            <div className="generated-files" aria-label="Generated files">
              {message.generatedFiles.map((file) => (
                <div className="generated-file-card" key={file.id}>
                  {file.content_type.startsWith("image/") && (
                    <a className="generated-file-preview-link" href={apiUrl(file.download_url)} target="_blank" rel="noreferrer">
                      <img className="generated-file-preview" src={apiUrl(file.download_url)} alt={`Preview of ${file.filename}`} loading="lazy" />
                    </a>
                  )}
                  <a className="generated-file" href={apiUrl(file.download_url)} download={file.filename}>
                    <span><strong>{file.filename}</strong><small>{file.content_type} · {file.size_bytes.toLocaleString()} bytes</small></span>
                    <span aria-hidden="true">Download</span>
                  </a>
                </div>
              ))}
            </div>
          )}
          {transferSources.length > 0 && transferSources.every((file) => file.kind !== "upload" || Boolean(file.upload_id)) && (
            <button className="message-transfer-button" type="button" onClick={() => setShowTransfer(true)}>Share files</button>
          )}
        </div>
        {message.operations && message.operations.length > 0 && (
          <div className="file-operation-list" aria-label="File processing status">
            {message.operations.map((operation, index) => (
              <div className={`file-operation file-operation--${operation.status}`} key={`${operation.operation}-${index}`}>
                <strong>{operation.status === "succeeded" ? "File processing complete" : operation.status === "partial" ? "Partially completed" : "Processing issue"}</strong>
                <span>{operation.message}</span>
              </div>
            ))}
          </div>
        )}
      </div>
      {showTransfer && <TransferDialog sources={transferSources} onClose={() => setShowTransfer(false)} />}
    </article>
  );
}
