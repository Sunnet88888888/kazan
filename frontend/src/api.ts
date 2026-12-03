import { QueryClient } from "@tanstack/react-query";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});
let accessToken = "";
let refreshPromise: Promise<boolean> | null = null;
export function setToken(value: string) {
  accessToken = value;
}
export async function refresh() {
  if (!refreshPromise)
    refreshPromise = fetch("/api/v1/auth/refresh", { method: "POST" })
      .then(async (r) => {
        if (!r.ok) return false;
        setToken((await r.json()).access_token);
        return true;
      })
      .finally(() => {
        refreshPromise = null;
      });
  return refreshPromise;
}
export async function api(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
  retry = true,
): Promise<any> {
  const headers: Record<string, string> = {
    Authorization: `Bearer ${accessToken}`,
  };
  if (body && !(body instanceof FormData))
    headers["Content-Type"] = "application/json";
  if (key) headers["Idempotency-Key"] = key;
  const response = await fetch("/api/v1" + path, {
    method,
    headers,
    body:
      body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
  });
  if (
    response.status === 401 &&
    retry &&
    !path.startsWith("/auth/") &&
    (await refresh())
  )
    return api(path, method, body, key, false);
  const data = await response.json();
  if (!response.ok)
    throw new Error(data.error?.message || "Не удалось выполнить запрос");
  return data;
}
export async function imageUrl(id: string) {
  const r = await fetch("/api/v1/attachments/" + id, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!r.ok) throw new Error("Фото недоступно");
  return URL.createObjectURL(await r.blob());
}
