// Tab-local credential, cleared on logout and never persisted by the application.
let reviewerKey = "";

export function setReviewerKey(key: string) {
  reviewerKey = key.trim();
}

export function fetchBackend(path: string, init: RequestInit = {}) {
  if (!path.startsWith("/api/reconflow/")) throw new Error("Unsupported API destination");
  const headers = new Headers(init.headers);
  if (reviewerKey) headers.set("Authorization", "Bearer " + reviewerKey);
  return fetch(path, { ...init, headers, cache: "no-store", redirect: "error" });
}
