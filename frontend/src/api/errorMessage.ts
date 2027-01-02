/** What to tell the user when a request fails. The server's own explanation wins when it gave one. */
export function requestErrorMessage(status: number | undefined, detail: unknown, code?: string): string {
  if (typeof detail === "string" && detail.trim() && detail !== "Internal Server Error") return detail;
  if (code === "ECONNABORTED" || code === "ETIMEDOUT") return "JurisGuard took too long to answer. Try again in a moment.";
  if (status === undefined) return "Cannot reach JurisGuard. Check your connection, then try again.";
  if (status === 401) return "Your session has ended. Sign in again.";
  if (status === 403) return "You do not have permission to do this.";
  if (status === 404) return "This record was not found. It may have been removed.";
  if (status === 413) return "This file is too large to upload.";
  if (status === 422) return "Some details were not accepted. Check them, then try again.";
  if (status === 429) return "Too many attempts. Wait a moment, then try again.";
  if (status >= 500) return "JurisGuard had a problem and could not finish. Try again in a moment.";
  return "JurisGuard could not complete this. Try again.";
}
