import { apiClient, unwrap } from "@/lib/api/client";

export type MediaType =
  | "image"
  | "video"
  | "audio"
  | "voice"
  | "document"
  | "avatar";

/** POST /media/upload-url — get a presigned S3 PUT URL. */
export async function getUploadUrl(params: {
  file_name: string;
  mime_type: string;
  file_size: number;
  conversation_id: string;
}) {
  const result = await apiClient.POST("/media/upload-url", { body: params });
  return unwrap(result);
}

/**
 * Upload a file to S3 using a presigned PUT URL, reporting progress.
 * Returns when the upload completes. Throws on HTTP error or abort.
 */
export function uploadToS3(
  presignedUrl: string,
  file: File,
  onProgress?: (percent: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", presignedUrl);
    xhr.setRequestHeader("Content-Type", file.type);

    xhr.upload.addEventListener("progress", (e) => {
      if (e.lengthComputable && onProgress) {
        onProgress(Math.round((e.loaded / e.total) * 100));
      }
    });

    xhr.addEventListener("load", () => {
      if (xhr.status >= 200 && xhr.status < 300) resolve();
      else reject(new Error(`S3 upload failed with status ${xhr.status}`));
    });

    xhr.addEventListener("error", () => reject(new Error("S3 upload network error")));
    xhr.addEventListener("abort", () => reject(new Error("S3 upload aborted")));

    xhr.send(file);
  });
}

/** POST /media/{id}/confirm — tell the API the S3 upload finished, trigger processing. */
export async function confirmUpload(mediaId: string) {
  const result = await apiClient.POST("/media/{id}/confirm", {
    params: { path: { id: mediaId } },
  });
  return unwrap(result);
}

/** GET /media/{id} — get media attachment status/metadata. */
export async function getMedia(mediaId: string) {
  const result = await apiClient.GET("/media/{id}", {
    params: { path: { id: mediaId } },
  });
  return unwrap(result);
}
