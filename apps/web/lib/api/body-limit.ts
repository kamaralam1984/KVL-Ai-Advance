/**
 * Request-body ceilings for the same-origin API proxy (app/api/v1/[...path]).
 * JSON requests stay small. File uploads (multipart: knowledge-base documents, CRM
 * imports, voice recordings) get a larger ceiling; the API enforces each feature's own
 * limit (15 MB documents, 5 MB imports, 2 MB audio) and returns a clear error.
 */
export const MAX_JSON_BODY_BYTES = 64 * 1024;
export const MAX_UPLOAD_BODY_BYTES = 16 * 1024 * 1024;
// A trained own-voice model (ONNX, ~60 MB zipped) is uploaded on exactly one route.
export const MAX_VOICE_MODEL_BODY_BYTES = 210 * 1024 * 1024;
const VOICE_MODEL_PATH = /\/voice-studio\/my-voice\/[0-9a-f-]{36}\/model$/;

export function bodyLimit(contentType: string | null, path = ""): number {
  if (!(contentType ?? "").toLowerCase().startsWith("multipart/form-data"))
    return MAX_JSON_BODY_BYTES;
  return VOICE_MODEL_PATH.test(path) ? MAX_VOICE_MODEL_BODY_BYTES : MAX_UPLOAD_BODY_BYTES;
}
