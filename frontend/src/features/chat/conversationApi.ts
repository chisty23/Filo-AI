import type { ChatMessage, FileOperationResult, GeneratedFile, MessageRole } from "./types";
import { apiUrl } from "./apiUrl";

interface ConversationRequestMessage {
  role: MessageRole;
  content: string;
  upload_id?: string;
  file_ids?: string[];
}

interface ConversationResponse {
  message: { role: "assistant"; content: string };
  provider: string;
  model: string;
  operations: FileOperationResult[];
  files: GeneratedFile[];
}

interface ApiErrorResponse {
  error?: { message?: string };
}

function toRequestMessage(message: ChatMessage): ConversationRequestMessage {
  const uploadIsAvailable = Boolean(
    message.uploadId
    && message.uploadExpiresInSeconds
    && Date.now() < message.createdAt + message.uploadExpiresInSeconds * 1000,
  );
  return {
    role: message.role,
    content: message.content,
    ...(uploadIsAvailable && message.uploadId ? { upload_id: message.uploadId } : {}),
    ...(uploadIsAvailable && message.attachments?.length
      ? { file_ids: message.attachments.map((file) => file.id) }
      : {}),
  };
}

export async function requestConversationReply(
  messages: ChatMessage[],
): Promise<Pick<ConversationResponse, "message" | "operations" | "files">> {
  let response: Response;
  try {
    response = await fetch(apiUrl("/api/v1/conversations/respond"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ messages: messages.slice(-100).map(toRequestMessage) }),
    });
  } catch {
    throw new Error("Could not reach Filo. Check your connection and try again.");
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error("Filo returned an unreadable response. Try again.");
  }

  if (!payload || typeof payload !== "object") {
    throw new Error("Filo returned an incomplete response. Try again.");
  }
  if (!response.ok) {
    const apiError = payload as ApiErrorResponse;
    throw new Error(apiError.error?.message ?? "Filo could not answer right now. Try again.");
  }

  const result = payload as ConversationResponse;
  if (
    !result.message
    || result.message.role !== "assistant"
    || typeof result.message.content !== "string"
    || !result.message.content.trim()
  ) {
    throw new Error("Filo returned an incomplete response. Try again.");
  }
  if (!Array.isArray(result.operations) || !Array.isArray(result.files)) {
    throw new Error("Filo returned an incomplete response. Try again.");
  }
  return { message: result.message, operations: result.operations, files: result.files };
}
