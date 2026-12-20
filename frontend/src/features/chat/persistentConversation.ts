import { getSupabaseSession } from "../../lib/supabaseAuth";
import type { ChatMessage } from "./types";

const SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL ?? "").trim().replace(/\/+$/, "");
const SUPABASE_KEY = (import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY ?? "").trim();
const CONVERSATION_KEY = "filo.supabase.conversation.v1";
let conversationCreation: Promise<string> | null = null;

interface StoredConversation { id: string; title: string; updated_at: string; }
interface StoredMessage { id: string; role: "user" | "assistant"; content: string; metadata: Record<string, unknown>; created_at: string; }

async function request(path: string, init: RequestInit = {}): Promise<Response> {
  const session = await getSupabaseSession();
  if (!session || !SUPABASE_URL || !SUPABASE_KEY) throw new Error("Filo cloud history is unavailable.");
  return fetch(`${SUPABASE_URL}/rest/v1/${path}`, {
    ...init,
    headers: {
      apikey: SUPABASE_KEY,
      Authorization: `Bearer ${session.accessToken}`,
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  });
}

function metadataFor(message: ChatMessage): Record<string, unknown> {
  return {
    createdAt: message.createdAt,
    attachments: message.attachments ?? [],
    uploadId: message.uploadId,
    uploadExpiresInSeconds: message.uploadExpiresInSeconds,
    operations: message.operations ?? [],
    generatedFiles: message.generatedFiles ?? [],
  };
}

function fromStored(row: StoredMessage): ChatMessage {
  const metadata = row.metadata ?? {};
  return {
    id: row.id,
    role: row.role,
    content: row.content,
    createdAt: typeof metadata.createdAt === "number" ? metadata.createdAt : Date.parse(row.created_at),
    ...(Array.isArray(metadata.attachments) ? { attachments: metadata.attachments as ChatMessage["attachments"] } : {}),
    ...(typeof metadata.uploadId === "string" ? { uploadId: metadata.uploadId } : {}),
    ...(typeof metadata.uploadExpiresInSeconds === "number" ? { uploadExpiresInSeconds: metadata.uploadExpiresInSeconds } : {}),
    ...(Array.isArray(metadata.operations) ? { operations: metadata.operations as ChatMessage["operations"] } : {}),
    ...(Array.isArray(metadata.generatedFiles) ? { generatedFiles: metadata.generatedFiles as ChatMessage["generatedFiles"] } : {}),
  };
}

async function getOrCreateConversation(ownerId: string): Promise<string> {
  if (conversationCreation) return conversationCreation;
  conversationCreation = (async () => {
    const saved = localStorage.getItem(CONVERSATION_KEY);
    if (saved) {
      const existing = await request(`conversations?select=id&id=eq.${encodeURIComponent(saved)}&limit=1`);
      if (existing.ok && (await existing.json() as Array<{ id: string }>).length) return saved;
      localStorage.removeItem(CONVERSATION_KEY);
    }
    const response = await request("conversations?select=id&order=updated_at.desc&limit=1");
    if (!response.ok) throw new Error("Could not load Filo cloud history.");
    const rows = await response.json() as Array<{ id: string }>;
    if (rows[0]?.id) {
      localStorage.setItem(CONVERSATION_KEY, rows[0].id);
      return rows[0].id;
    }
    const created = await request("conversations", {
      method: "POST",
      headers: { Prefer: "return=representation" },
      body: JSON.stringify({ title: "New chat", owner_id: ownerId }),
    });
    if (!created.ok) throw new Error("Could not create a Filo cloud conversation.");
    const result = await created.json() as Array<{ id: string }>;
    const id = result[0]?.id;
    if (!id) throw new Error("Filo cloud history returned an invalid conversation.");
    localStorage.setItem(CONVERSATION_KEY, id);
    return id;
  })();
  try { return await conversationCreation; }
  finally { conversationCreation = null; }
}

/** Restores the latest conversation belonging to the signed-in anonymous user. */
export async function restoreCloudConversation(): Promise<ChatMessage[] | null> {
  if (!SUPABASE_URL || !SUPABASE_KEY) return null;
  try {
    const session = await getSupabaseSession();
    if (!session) return null;
    const response = await request("conversations?select=id&order=updated_at.desc&limit=1");
    if (!response.ok) return null;
    const conversations = await response.json() as Array<{ id: string }>;
    const conversationId = conversations[0]?.id;
    if (!conversationId) return [];
    localStorage.setItem(CONVERSATION_KEY, conversationId);
    const messagesResponse = await request(`messages?select=id,role,content,metadata,created_at&conversation_id=eq.${encodeURIComponent(conversationId)}&order=created_at.asc&limit=100`);
    if (!messagesResponse.ok) return null;
    const rows = await messagesResponse.json() as StoredMessage[];
    return rows.map(fromStored);
  } catch {
    return null;
  }
}

/** Saves messages using the user's JWT; Supabase RLS enforces row ownership. */
export async function saveCloudConversation(messages: ChatMessage[]): Promise<void> {
  if (!messages.length || !SUPABASE_URL || !SUPABASE_KEY) return;
  const session = await getSupabaseSession();
  if (!session) return;
  const conversationId = await getOrCreateConversation(session.userId);
  const latestUserText = [...messages].reverse().find((message) => message.role === "user")?.content ?? "New chat";
  const title = latestUserText.slice(0, 80) || "New chat";
  const update = await request(`conversations?id=eq.${encodeURIComponent(conversationId)}`, {
    method: "PATCH",
    body: JSON.stringify({ title, updated_at: new Date().toISOString() }),
  });
  if (!update.ok) throw new Error("Could not update Filo cloud conversation.");
  const rows = messages.slice(-100).map((message) => ({
    id: message.id,
    conversation_id: conversationId,
    owner_id: session.userId,
    role: message.role,
    content: message.content.slice(0, 16000),
    metadata: metadataFor(message),
  }));
  const saved = await request("messages?on_conflict=id", {
    method: "POST",
    headers: { Prefer: "resolution=merge-duplicates,return=minimal" },
    body: JSON.stringify(rows),
  });
  if (!saved.ok) throw new Error("Could not save Filo cloud messages.");
}

export async function clearCloudConversation(): Promise<void> {
  const id = localStorage.getItem(CONVERSATION_KEY);
  if (!id || !SUPABASE_URL || !SUPABASE_KEY) return;
  const response = await request(`conversations?id=eq.${encodeURIComponent(id)}`, { method: "DELETE" });
  if (!response.ok) throw new Error("Could not clear Filo cloud conversation.");
  localStorage.removeItem(CONVERSATION_KEY);
}
