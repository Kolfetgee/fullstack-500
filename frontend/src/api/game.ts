import { useQuery } from "@tanstack/react-query";
import type { Game, Summary, Page, Result } from "../model";
const profile = "fs500.player";
const selected = "fs500.game";
export class Failure extends Error {
  constructor(
    public code: string,
    msg: string,
  ) {
    super(msg);
  }
}
export async function api<T>(
  url: string,
  method = "GET",
  body?: unknown,
  key?: string,
): Promise<T> {
  const headers: Record<string, string> = {};
  const token = localStorage.getItem(profile);
  if (token) headers["X-Player-Token"] = token;
  if (key) headers["Idempotency-Key"] = key;
  if (body) headers["Content-Type"] = "application/json";
  const r = await fetch("/api/v1" + url, {
    method,
    headers,
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(45000),
  });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new Failure(
      e.error_code || "OFFLINE",
      e.error_code === "VALIDATION_ERROR"
        ? "Проверьте значения полей"
        : e.detail || "Нет связи с сервером",
    );
  }
  return await r.json();
}
export async function command(url: string, method: string, body?: unknown) {
  const signature = JSON.stringify([url, method, body]);
  const pending = "fs500.pending";
  const last = JSON.parse(sessionStorage.getItem(pending) || "null");
  const key = last?.signature === signature ? last.key : crypto.randomUUID();
  sessionStorage.setItem(pending, JSON.stringify({ signature, key }));
  const call = () => api<Result>(url, method, body, key);
  try {
    const result = await call().catch((e) => {
      if (
        e instanceof Failure &&
        !["OFFLINE", "SERVICE_UNAVAILABLE"].includes(e.code)
      )
        throw e;
      return call();
    });
    sessionStorage.removeItem(pending);
    return result;
  } catch (e) {
    if (
      e instanceof Failure &&
      !["OFFLINE", "SERVICE_UNAVAILABLE"].includes(e.code)
    )
      sessionStorage.removeItem(pending);
    throw e;
  }
}
export const gameURL = (id: string) => "/games/" + id;
export function selectGame(id: string) {
  localStorage.setItem(selected, id);
}
export async function start() {
  if (!localStorage.getItem(profile)) {
    const s = await api<{ player_token: string }>("/session/init", "POST", {});
    localStorage.setItem(profile, s.player_token);
  }
  const id = localStorage.getItem(selected);
  if (id)
    try {
      return await api<Game>(gameURL(id));
    } catch (e) {
      if (!(
        e instanceof Failure && ["FORBIDDEN", "NOT_FOUND"].includes(e.code)
      ))
        throw e;
    }
  const saves = await api<Page<Summary>>("/games?limit=1");
  const next =
    saves.items[0]?.id ||
    (await command("/games", "POST", { name: "Своя лавка" })).id!;
  selectGame(next);
  return api<Game>(gameURL(next));
}
export function useRead<T>(url: string, version: number) {
  return useQuery<T>({
    queryKey: [url, version],
    queryFn: () => api<T>(url),
    enabled: !!url,
  });
}
