// Couche CRUD générique sur les référentiels REST (§13.1, §13.3).
//
// Applique une fois pour toutes les conventions du contrat :
//  - **id ou uuid** : lookup `/ressource/{id}` ou `/ressource/uuid:{uuid}`.
//  - **création idempotente** : le client génère l'`uuid` v4 et l'envoie (renvoyer le même
//    `uuid` renvoie l'existant, 200 au lieu de 201 — géré côté serveur).
//  - **concurrence optimiste** : la mise à jour renvoie l'`updatedAt` lu ; 409 si périmé.
//  - **suppression logique** : `DELETE` pose `isDeleted` côté serveur.
// Aucune règle métier ni arithmétique monétaire ici : le serveur tranche (§décisions front).

import { api } from "./api";
import { uuidv4 } from "./uuid";

/** Champs communs à tout référentiel (famille « sync complète », §1 des notes). */
export interface Entity {
  id: number;
  uuid: string;
  updatedAt?: string;
  isDeleted?: boolean;
}

/** Enveloppe de pagination DRF (`PageNumberPagination`). */
export interface Paginated<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface ListParams {
  page?: number;
  [k: string]: string | number | boolean | undefined;
}

/** Clé de lookup : un nombre → `id`, une chaîne → `uuid:{uuid}` (§13.1). */
export function refKey(ref: number | string): string {
  return typeof ref === "number" ? String(ref) : `uuid:${ref}`;
}

export interface Resource<T extends Entity, W extends object = Record<string, unknown>> {
  path: string;
  list: (params?: ListParams) => Promise<Paginated<T>>;
  get: (ref: number | string) => Promise<T>;
  create: (payload: W & { uuid?: string }) => Promise<T>;
  update: (ref: number | string, payload: W & { updatedAt?: string }) => Promise<T>;
  remove: (ref: number | string) => Promise<void>;
}

/** Fabrique un client typé pour un référentiel. `T` = forme lue, `W` = charge d'écriture. */
export function createResource<T extends Entity, W extends object = Record<string, unknown>>(
  path: string,
): Resource<T, W> {
  return {
    path,
    list: (params) => api.get<Paginated<T>>(path, params),
    get: (ref) => api.get<T>(`${path}/${refKey(ref)}`),
    // uuid d'abord : la charge peut le surcharger (replay d'une création interrompue).
    create: (payload) => api.post<T>(path, { uuid: uuidv4(), ...payload }),
    update: (ref, payload) => api.put<T>(`${path}/${refKey(ref)}`, payload),
    remove: (ref) => api.del<void>(`${path}/${refKey(ref)}`),
  };
}
