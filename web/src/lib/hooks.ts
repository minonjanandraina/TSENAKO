// Hooks React Query génériques sur un `Resource` (liste + mutations), avec invalidation
// du cache et toasts de retour. Mutualise le câblage commun à tous les écrans référentiels.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useToast } from "@/lib/toast";

import type { Entity, ListParams, Resource } from "./crud";
import { errorMessage } from "./errors";

/** Liste paginée d'un référentiel. */
export function useList<T extends Entity, W extends object = Record<string, unknown>>(
  resource: Resource<T, W>,
  params?: ListParams,
) {
  return useQuery({
    queryKey: [resource.path, params ?? {}],
    queryFn: () => resource.list(params),
    placeholderData: (prev) => prev, // garde l'affichage pendant la pagination
  });
}

export interface SaveVars<W> {
  ref?: number | string; // présent = mise à jour, absent = création
  payload: W;
}

/** Création / mise à jour unifiées (idempotence + concurrence portées par le `Resource`). */
export function useSave<T extends Entity, W extends object = Record<string, unknown>>(
  resource: Resource<T, W>,
) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: ({ ref, payload }: SaveVars<W>) =>
      ref != null ? resource.update(ref, payload) : resource.create(payload),
    onSuccess: (_data, { ref }) => {
      void qc.invalidateQueries({ queryKey: [resource.path] });
      toast.success(ref != null ? "Modifications enregistrées." : "Création effectuée.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
}

/** Suppression logique. */
export function useRemove<T extends Entity, W extends object = Record<string, unknown>>(
  resource: Resource<T, W>,
) {
  const qc = useQueryClient();
  const toast = useToast();
  return useMutation({
    mutationFn: (ref: number | string) => resource.remove(ref),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: [resource.path] });
      toast.success("Élément supprimé.");
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
}
