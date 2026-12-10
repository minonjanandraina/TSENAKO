import { create } from "zustand";

import type { Privilege } from "./privileges";

// Contexte utilisateur renvoyé par GET /auth/me (§13.2).
export interface AuthContext {
  user: { username: string; uuid: string; email?: string };
  company: { id: number; uuid: string; name: string };
  roles: string[];
  privileges: string[];
  mustChangePassword?: boolean;
  stores: { id: number; uuid: string; name: string }[];
  storages: { id: number; uuid: string; name: string }[];
  settings: Record<string, string>;
}

interface SessionState {
  access: string | null;
  refresh: string | null;
  context: AuthContext | null;
  activeStoreId: number | null;
  setTokens: (access: string, refresh: string) => void;
  setAccess: (access: string) => void;
  setContext: (context: AuthContext) => void;
  setActiveStore: (storeId: number | null) => void;
  clear: () => void;
}

// Sprint 0 : jetons en mémoire (perdus au rechargement). La persistance du `refresh`
// (sécurité XSS) est une décision à trancher — voir conception_front.md §8.
export const useSession = create<SessionState>((set) => ({
  access: null,
  refresh: null,
  context: null,
  activeStoreId: null,
  setTokens: (access, refresh) => set({ access, refresh }),
  setAccess: (access) => set({ access }),
  setContext: (context) =>
    set((s) => ({
      context,
      activeStoreId: s.activeStoreId ?? context.stores[0]?.id ?? null,
    })),
  setActiveStore: (activeStoreId) => set({ activeStoreId }),
  clear: () => set({ access: null, refresh: null, context: null, activeStoreId: null }),
}));

/** Vrai si l'utilisateur détient au moins un des privilèges (RG-X6). */
export function can(privileges: string[] | undefined, ...required: Privilege[]): boolean {
  if (!privileges) return false;
  return required.some((p) => privileges.includes(p));
}

/** Privilèges de l'utilisateur connecté (réactif). */
export function usePrivileges(): string[] | undefined {
  return useSession((s) => s.context?.privileges);
}

/** Raccourci réactif : `useCan("sale.pay")`. */
export function useCan(...required: Privilege[]): boolean {
  return can(usePrivileges(), ...required);
}
