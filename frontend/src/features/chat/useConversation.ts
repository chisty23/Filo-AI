import { useCallback, useEffect, useRef, useState } from "react";
import { requestConversationReply } from "./conversationApi";
import { uploadFiles } from "./uploadsApi";
import type { UploadedFile } from "./uploadsApi";
import type { ChatMessage, ConversationState } from "./types";
import { clearCloudConversation, restoreCloudConversation, saveCloudConversation } from "./persistentConversation";

const HISTORY_STORAGE_KEY = "filo.chat-history.v1";
const MAX_SAVED_MESSAGES = 100;

function loadSavedMessages(): ChatMessage[] {
  try {
    const saved = window.localStorage.getItem(HISTORY_STORAGE_KEY);
    if (!saved) return [];
    const parsed: unknown = JSON.parse(saved);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((message): message is ChatMessage => (
        Boolean(message)
        && typeof message === "object"
        && typeof message.id === "string"
        && (message.role === "user" || message.role === "assistant")
        && typeof message.content === "string"
        && typeof message.createdAt === "number"
      ))
      .slice(-MAX_SAVED_MESSAGES);
  } catch {
    return [];
  }
}

function createMessage(role: ChatMessage["role"], content: string): ChatMessage {
  return {
    id: crypto.randomUUID(),
    role,
    content,
    createdAt: Date.now(),
  };
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Filo could not answer right now. Try again.";
}

export function useConversation() {
  const [state, setState] = useState<ConversationState>(() => ({
    messages: loadSavedMessages(),
    isResponding: false,
    errorMessage: null,
  }));
  const messagesRef = useRef<ChatMessage[]>(state.messages);
  const turnInFlight = useRef(false);

  useEffect(() => {
    if (state.messages.length) return;
    let active = true;
    void restoreCloudConversation().then((saved) => {
      if (!active || !saved?.length || messagesRef.current.length) return;
      messagesRef.current = saved;
      setState({ messages: saved, isResponding: false, errorMessage: null });
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    messagesRef.current = state.messages;
    try {
      if (state.messages.length) {
        window.localStorage.setItem(
          HISTORY_STORAGE_KEY,
          JSON.stringify(state.messages.slice(-MAX_SAVED_MESSAGES)),
        );
      } else {
        window.localStorage.removeItem(HISTORY_STORAGE_KEY);
      }
    } catch {
      // Chat remains usable if browser storage is unavailable or full.
    }
    if (state.messages.length) {
      void saveCloudConversation(state.messages).catch(() => undefined);
    }
  }, [state.messages]);

  const requestReply = useCallback(async (history: ChatMessage[]) => {
    setState({ messages: history, isResponding: true, errorMessage: null });
    try {
      const response = await requestConversationReply(history);
      const assistantMessage: ChatMessage = {
        ...createMessage("assistant", response.message.content),
        operations: response.operations,
        generatedFiles: response.files,
      };
      const updatedMessages = [...history, assistantMessage];
      messagesRef.current = updatedMessages;
      setState({ messages: updatedMessages, isResponding: false, errorMessage: null });
    } catch (error) {
      setState({ messages: history, isResponding: false, errorMessage: errorMessage(error) });
    }
  }, []);

  const sendMessage = useCallback(async (
    value: string,
    files: File[] = [],
    onProgress: (progress: number) => void = () => undefined,
  ): Promise<boolean> => {
    const content = value.trim();
    if (turnInFlight.current || (!content && files.length === 0)) return false;
    turnInFlight.current = true;

    try {
      let attachments: UploadedFile[] = [];
      let uploadId: string | undefined;
      let uploadExpiresInSeconds: number | undefined;
      if (files.length > 0) {
        const uploadedBatch = await uploadFiles(files, onProgress);
        attachments = uploadedBatch.files;
        uploadId = uploadedBatch.upload_id;
        uploadExpiresInSeconds = uploadedBatch.expires_in_seconds;
      }

      const messageContent = content || `Attached ${attachments.length} ${attachments.length === 1 ? "file" : "files"}.`;
      const userMessage: ChatMessage = {
        ...createMessage("user", messageContent),
        ...(attachments.length ? { attachments } : {}),
        ...(uploadId ? { uploadId } : {}),
        ...(uploadExpiresInSeconds ? { uploadExpiresInSeconds } : {}),
      };
      const history = [...messagesRef.current, userMessage];
      if (!content) {
        const assistantMessage = createMessage(
          "assistant",
          "I've received your files. How can I help you with them? I can help with understanding, summarizing, analyzing, organizing, and converting files.",
        );
        const updatedMessages = [...history, assistantMessage];
        messagesRef.current = updatedMessages;
        setState({ messages: updatedMessages, isResponding: false, errorMessage: null });
        return true;
      }
      messagesRef.current = history;
      await requestReply(history);
      return true;
    } finally {
      turnInFlight.current = false;
    }
  }, [requestReply]);

  const retryLastTurn = useCallback(async () => {
    const latestMessage = messagesRef.current[messagesRef.current.length - 1];
    if (turnInFlight.current || latestMessage?.role !== "user") return;
    turnInFlight.current = true;
    try {
      await requestReply(messagesRef.current);
    } finally {
      turnInFlight.current = false;
    }
  }, [requestReply]);

  const clearConversation = useCallback(() => {
    void clearCloudConversation().catch(() => undefined);
    messagesRef.current = [];
    setState({ messages: [], isResponding: false, errorMessage: null });
  }, []);

  return { ...state, sendMessage, retryLastTurn, clearConversation };
}
