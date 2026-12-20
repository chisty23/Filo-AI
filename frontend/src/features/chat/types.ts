export type MessageRole = "user" | "assistant";
import type { UploadedFile } from "./uploadsApi";

export interface ChatMessage {
  id: string;
  role: MessageRole;
  content: string;
  createdAt: number;
  attachments?: UploadedFile[];
  uploadId?: string;
  uploadExpiresInSeconds?: number;
  operations?: FileOperationResult[];
  generatedFiles?: GeneratedFile[];
}

export interface FileOperationResult {
  operation: string;
  status: "succeeded" | "failed" | "partial";
  message: string;
  file_ids: string[];
}

export interface GeneratedFile {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  download_url: string;
}

export interface ConversationState {
  messages: ChatMessage[];
  isResponding: boolean;
  errorMessage: string | null;
}
