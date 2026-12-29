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

export interface SignupInput {
  companyName: string;
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  /** Champ piège anti-robot : toujours vide pour un humain. */
  website?: string;
}

/** Inscription gratuite d'une entreprise (RG-X14) : un lien d'activation part par email. */
export function signup(input: SignupInput) {
  return request<{ status: "pending"; email: string; emailSent: boolean }>("/auth/signup", {
    method: "POST",
    body: input,
    auth: false,
  });
}

/** Mot de passe oublié : envoie un lien par email (réponse identique si le compte n'existe pas). */
export function forgotPassword(email: string) {
  return request<{ status: "ok" }>("/auth/password/forgot", {
    method: "POST",
    body: { email },
    auth: false,
  });
}

/** Vérifie un lien « mot de passe oublié ». */
export function checkPasswordReset(uid: string, token: string) {
  return request<{ username: string; email: string }>(
    `/auth/password/reset?uid=${encodeURIComponent(uid)}&token=${encodeURIComponent(token)}`,
    { auth: false },
  );
}

/** Pose le nouveau mot de passe (lien à usage unique, 2 h). */
export function resetPassword(uid: string, token: string, password: string) {
  return request<{ username: string }>("/auth/password/reset", {
    method: "POST",
    body: { uid, token, password },
    auth: false,
  });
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
