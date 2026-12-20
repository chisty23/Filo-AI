export interface TransferSource {
  kind: "upload" | "generated";
  upload_id?: string;
  file_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
}

export interface TransferFile {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  download_url: string;
}

export interface TransferCreated {
  share_url: string;
  qr_code_data_url: string;
  expires_at: string;
  expires_in_seconds: number;
  files: TransferFile[];
}

interface TransferManifest {
  expires_at: string;
  expires_in_seconds: number;
  files: TransferFile[];
}

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
export function apiUrl(path: string): string {
  return `${apiBaseUrl}${path}`;
}

async function readError(response: Response): Promise<string> {
  try {
    const payload = await response.json() as { error?: { message?: string } };
    return payload.error?.message ?? "The transfer request could not be completed.";
  } catch {
    return "The transfer request could not be completed.";
  }
}

export async function createTransfer(files: TransferSource[]): Promise<TransferCreated> {
  const response = await fetch(apiUrl("/api/v1/transfers"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ files: files.map(({ kind, upload_id, file_id }) => ({ kind, ...(upload_id ? { upload_id } : {}), file_id })) }),
  });
  if (!response.ok) throw new Error(await readError(response));
  return await response.json() as TransferCreated;
}

export async function getTransfer(token: string): Promise<TransferManifest> {
  const response = await fetch(apiUrl(`/api/v1/transfers/${encodeURIComponent(token)}`));
  if (!response.ok) throw new Error(await readError(response));
  return await response.json() as TransferManifest;
}

export async function revokeTransfer(shareUrl: string): Promise<void> {
  const parts = new URL(shareUrl).pathname.split("/").filter(Boolean);
  const token = parts[parts.length - 1];
  if (!token) throw new Error("The transfer link is invalid.");
  const response = await fetch(apiUrl(`/api/v1/transfers/${encodeURIComponent(token)}`), { method: "DELETE" });
  if (!response.ok) throw new Error(await readError(response));
}
