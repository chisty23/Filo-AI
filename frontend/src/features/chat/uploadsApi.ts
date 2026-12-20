import { apiUrl } from "./apiUrl";

export interface UploadedFile {
  id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  extension: string;
}

export interface UploadedBatch {
  upload_id: string;
  expires_in_seconds: number;
  files: UploadedFile[];
}

interface ApiErrorResponse {
  error?: { message?: string };
}

export function uploadFiles(
  files: File[],
  onProgress: (progress: number) => void,
): Promise<UploadedBatch> {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    const body = new FormData();
    files.forEach((file) => body.append("files", file));

    request.open("POST", apiUrl("/api/v1/uploads"));
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) {
        onProgress(Math.min(100, Math.round((event.loaded / event.total) * 100)));
      }
    };
    request.onerror = () => reject(new Error("Could not reach Filo. Check your connection and try again."));
    request.onabort = () => reject(new Error("The upload was cancelled."));
    request.onload = () => {
      let response: (UploadedBatch | ApiErrorResponse) | null;
      try {
        response = JSON.parse(request.responseText) as (UploadedBatch | ApiErrorResponse) | null;
      } catch {
        reject(new Error("Filo returned an unreadable upload response."));
        return;
      }

      if (!response || typeof response !== "object") {
        reject(new Error("Filo returned an incomplete upload response."));
        return;
      }
      if (request.status < 200 || request.status >= 300) {
        const message = "error" in response && typeof response.error?.message === "string"
          ? response.error.message
          : "The upload could not be completed.";
        reject(new Error(message));
        return;
      }

      if (
        !("files" in response)
        || typeof response.upload_id !== "string"
        || typeof response.expires_in_seconds !== "number"
        || !Array.isArray(response.files)
        || !response.files.every(isUploadedFile)
      ) {
        reject(new Error("Filo returned an incomplete upload response."));
        return;
      }
      resolve({
        upload_id: response.upload_id,
        expires_in_seconds: response.expires_in_seconds,
        files: response.files,
      });
    };
    request.send(body);
  });
}

function isUploadedFile(value: unknown): value is UploadedFile {
  if (!value || typeof value !== "object") return false;
  const file = value as Record<string, unknown>;
  return typeof file.id === "string"
    && typeof file.filename === "string"
    && typeof file.content_type === "string"
    && typeof file.size_bytes === "number"
    && typeof file.extension === "string";
}

export function formatFileSize(sizeBytes: number): string {
  if (sizeBytes < 1024) return `${sizeBytes} B`;
  if (sizeBytes < 1024 * 1024) return `${(sizeBytes / 1024).toFixed(1)} KB`;
  return `${(sizeBytes / (1024 * 1024)).toFixed(1)} MB`;
}
