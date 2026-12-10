import { api, request } from "@/lib/api";

import { type AuthContext, useSession } from "./session";

interface TokenPair {
  access: string;
  refresh: string;
}

/** Connexion : /auth/token puis chargement du contexte /auth/me. */
export async function login(username: string, password: string): Promise<AuthContext> {
  const tokens = await request<TokenPair>("/auth/token", {
    method: "POST",
    body: { username, password },
    auth: false,
  });
  useSession.getState().setTokens(tokens.access, tokens.refresh);
  const context = await api.get<AuthContext>("/auth/me");
  useSession.getState().setContext(context);
  return context;
}

/** Recharge le contexte (ex. après reconnexion). */
export async function fetchMe(): Promise<AuthContext> {
  const context = await api.get<AuthContext>("/auth/me");
  useSession.getState().setContext(context);
  return context;
}

/** Déconnexion : blackliste le refresh puis vide la session. */
export async function logout(): Promise<void> {
  const { refresh, clear } = useSession.getState();
  try {
    if (refresh) await api.post("/auth/logout", { refresh });
  } finally {
    clear();
  }
}

/** Lien d'invitation : vérifie uid / token et renvoie l'identifiant du compte à activer. */
export function checkActivation(uid: string, token: string) {
  return request<{ username: string; email: string }>(
    `/auth/activate?uid=${encodeURIComponent(uid)}&token=${encodeURIComponent(token)}`,
    { auth: false },
  );
}

/** Active le compte invité avec le mot de passe choisi (lien à usage unique). */
export function activate(uid: string, token: string, password: string) {
  return request<{ username: string }>("/auth/activate", {
    method: "POST",
    body: { uid, token, password },
    auth: false,
  });
}

/** Change son mot de passe ; lève l'obligation de changement puis recharge le contexte. */
export async function changePassword(oldPassword: string, newPassword: string): Promise<void> {
  await api.put("/auth/me/password", { oldPassword, newPassword });
  await fetchMe();
}
