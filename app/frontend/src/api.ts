function friendlyError(text: string, fallback: string) {
  try {
    const data = JSON.parse(text);
    if (typeof data?.detail === "string") return data.detail;
  } catch {
    // Keep the raw text when the server did not send JSON.
  }
  return text || fallback;
}

export async function api<T>(path: string, options: RequestInit = {}, pin?: string): Promise<T> {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (pin) headers.set("X-Parent-Pin", pin);
  const res = await fetch(path, { ...options, headers });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(friendlyError(text, res.statusText));
  }
  const type = res.headers.get("content-type") || "";
  if (type.includes("application/json")) return res.json();
  return undefined as T;
}
