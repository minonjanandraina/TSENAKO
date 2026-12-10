import { useSession } from "@/auth/session";

import { API_BASE } from "./config";
import { ApiError, type ApiErrorBody } from "./errors";

interface RequestOptions {
  method?: string;
  body?: unknown;
  auth?: boolean; // false pour /auth/token (pas de Bearer)
  query?: Record<string, string | number | boolean | undefined>;
}

function buildUrl(path: string, query?: RequestOptions["query"]): string {
  const url = new URL(API_BASE + path, window.location.origin);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
    }
  }
  return url.pathname + url.search;
}

async function parse<T>(res: Response): Promise<T> {
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: unknown;
  try {
    data = text ? JSON.parse(text) : undefined;
  } catch {
    // Corps non JSON (page d'erreur d'un proxy, 502…) : on n'expose pas le HTML brut.
    if (!res.ok) throw new ApiError(res.status, {});
    throw new ApiError(res.status, {
      code: "BAD_RESPONSE",
      message: "Réponse du serveur illisible.",
    });
  }
  if (!res.ok) throw new ApiError(res.status, (data ?? {}) as ApiErrorBody);
  return data as T;
}

// Un seul refresh à la fois : des 401 simultanés partagent la même tentative. Sinon, le
// serveur faisant tourner le jeton de renouvellement (ROTATE + BLACKLIST), la 2e requête
// présenterait un jeton déjà blacklisté et déconnecterait l'utilisateur.
let refreshing: Promise<string | null> | null = null;

/** Tente un refresh du jeton d'accès. Renvoie le nouveau jeton ou null (session vidée). */
function tryRefresh(): Promise<string | null> {
  refreshing ??= doRefresh().finally(() => {
    refreshing = null;
  });
  return refreshing;
}

async function doRefresh(): Promise<string | null> {
  const { refresh, setTokens, clear } = useSession.getState();
  if (!refresh) {
    clear();
    return null;
  }
  try {
    const res = await fetch(buildUrl("/auth/token/refresh"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh }),
    });
    if (!res.ok) {
      clear();
      return null;
    }
    const data = (await res.json()) as { access: string; refresh?: string };
    // Rotation : le serveur renvoie un nouveau `refresh` et blackliste l'ancien.
    setTokens(data.access, data.refresh ?? refresh);
    return data.access;
  } catch {
    return null; // réseau coupé : on garde la session, la requête échouera proprement
  }
}

async function send(path: string, opts: RequestOptions, access: string | null): Promise<Response> {
  try {
    return await rawSend(path, opts, access);
  } catch {
    // fetch ne lève qu'en cas d'échec réseau (serveur injoignable, coupure) : status 0.
    throw new ApiError(0, { code: "NETWORK" });
  }
}

async function rawSend(
  path: string,
  opts: RequestOptions,
  access: string | null,
): Promise<Response> {
  const headers: Record<string, string> = {};
  const isForm = opts.body instanceof FormData;
  // Pour un envoi multipart, laisser le navigateur poser le Content-Type (avec le boundary).
  if (opts.body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (opts.auth !== false && access) headers["Authorization"] = `Bearer ${access}`;
  let body: BodyInit | undefined;
  if (opts.body !== undefined) body = isForm ? (opts.body as FormData) : JSON.stringify(opts.body);
  return fetch(buildUrl(path, opts.query), {
    method: opts.method ?? "GET",
    headers,
    body,
  });
}

/** Requête API typée. Gère l'injection du Bearer et un refresh silencieux unique sur 401. */
export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const { access } = useSession.getState();
  let res = await send(path, opts, access);

  if (res.status === 401 && opts.auth !== false) {
    const fresh = await tryRefresh();
    if (fresh) res = await send(path, opts, fresh);
  }
  return parse<T>(res);
}

/** Lecture d'un fichier protégé (média, export CSV) en `Blob`, avec le Bearer. */
async function requestBlob(path: string, query?: RequestOptions["query"]): Promise<Blob> {
  const { access } = useSession.getState();
  let res = await send(path, { query }, access);
  if (res.status === 401) {
    const fresh = await tryRefresh();
    if (fresh) res = await send(path, { query }, fresh);
  }
  if (!res.ok) return parse<Blob>(res); // lève ApiError avec le corps {code, message}
  return res.blob();
}

export const api = {
  get: <T>(path: string, query?: RequestOptions["query"]) => request<T>(path, { query }),
  post: <T>(path: string, body?: unknown, opts: RequestOptions = {}) =>
    request<T>(path, { ...opts, method: "POST", body }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  /** Fichier protégé (média, export CSV) en `Blob`, avec le Bearer. */
  blob: (path: string, query?: RequestOptions["query"]) => requestBlob(path, query),
  /** Envoi d'un fichier (multipart). Utilisé pour les médias `PUT /media/{entity}/{uuid}`. */
  upload: <T>(path: string, field: string, file: File) => {
    const form = new FormData();
    form.append(field, file);
    return request<T>(path, { method: "PUT", body: form });
  },
};
