// Écran de gestion générique d'un référentiel : liste paginée + recherche + création /
// édition en modale + suppression logique, avec droits reflétés par rôle (RG-X6).
// Les conventions (idempotence, concurrence, soft-delete) viennent de `Resource` / des hooks.
import type { Privilege } from "@/auth/privileges";
import { type ReactNode, useMemo, useState } from "react";

import { can, usePrivileges } from "@/auth/session";
import type { Entity, Resource } from "@/lib/crud";
import { useList, useRemove, useSave } from "@/lib/hooks";

import { CrudForm, type FieldSpec, type FormValues } from "./CrudForm";
import { type Column, DataTable } from "./DataTable";
import { Modal } from "./Modal";

const PAGE_SIZE = 50; // fixé côté serveur (DRF PageNumberPagination)

interface ResourceManagerProps<T extends Entity, W extends object = Record<string, unknown>> {
  title: string;
  resource: Resource<T, W>;
  writePrivilege: Privilege;
  columns: Column<T>[];
  fields: FieldSpec[];
  toForm: (row: T) => FormValues;
  toPayload: (values: FormValues) => W;
  /** Valeurs initiales d'un nouveau formulaire (ex. case « actif » cochée, unité par défaut). */
  createDefaults?: FormValues;
  newLabel?: string;
  /** Recherche côté client sur la page chargée (le serveur ne filtre pas les référentiels). */
  searchText?: (row: T) => string;
  /** Actions supplémentaires par ligne (ex. prix, photo), insérées avant Éditer / Supprimer. */
  rowActions?: (row: T) => ReactNode;
  /** Intro / aide affichée sous le titre. */
  intro?: ReactNode;
  /** Création spécifique (écran ou modale propre) à la place du formulaire générique. */
  onCreate?: () => void;
  /** Taille de la modale de saisie (`wide` = 3× la largeur standard). */
  modalSize?: "normal" | "wide";
}

export function ResourceManager<T extends Entity, W extends object = Record<string, unknown>>({
  title,
  resource,
  writePrivilege,
  columns,
  fields,
  toForm,
  toPayload,
  createDefaults,
  newLabel = "Nouveau",
  searchText,
  rowActions,
  intro,
  onCreate,
  modalSize,
}: ResourceManagerProps<T, W>) {
  const privileges = usePrivileges();
  const canWrite = can(privileges, writePrivilege);

  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<T | null>(null);
  const [creating, setCreating] = useState(false);

  const list = useList(resource, { page });
  const save = useSave(resource);
  const remove = useRemove(resource);

  const rows = useMemo(() => {
    const all = list.data?.results ?? [];
    if (!search.trim() || !searchText) return all;
    const q = search.trim().toLowerCase();
    return all.filter((r) => searchText(r).toLowerCase().includes(q));
  }, [list.data, search, searchText]);

  const total = list.data?.count ?? 0;
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE));

  function openCreate() {
    if (onCreate) return onCreate();
    setEditing(null);
    setCreating(true);
  }

  function submit(values: FormValues) {
    const payload = toPayload(values);
    save.mutate(
      editing ? { ref: editing.id, payload: { ...payload, updatedAt: editing.updatedAt } } : { payload },
      {
        onSuccess: () => {
          setCreating(false);
          setEditing(null);
        },
      },
    );
  }

  function onDelete(row: T) {
    if (window.confirm(`Supprimer « ${searchText ? searchText(row) : row.id} » ?`)) {
      remove.mutate(row.id);
    }
  }

  const modalOpen = creating || editing !== null;

  const defaultActions = (row: T): ReactNode => (
    <>
      {rowActions?.(row)}
      {canWrite && (
        <>
          <button className="btn-link" onClick={() => setEditing(row)}>
            Éditer
          </button>
          <button className="btn-link btn-danger" onClick={() => onDelete(row)}>
            Supprimer
          </button>
        </>
      )}
    </>
  );

  return (
    <section>
      <div className="page-header">
        <h1>{title}</h1>
        {canWrite && (
          <button onClick={openCreate}>{newLabel}</button>
        )}
      </div>
      {intro && <p className="muted">{intro}</p>}

      {searchText && (
        <input
          className="search"
          type="search"
          placeholder="Rechercher…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      )}

      <DataTable
        columns={columns}
        rows={rows}
        isLoading={list.isLoading}
        error={list.error}
        rowActions={rowActions || canWrite ? defaultActions : undefined}
        emptyLabel={search ? "Aucun résultat pour cette recherche." : "Aucun élément."}
      />

      {lastPage > 1 && (
        <div className="pager">
          <button
            className="btn-secondary"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
          >
            Précédent
          </button>
          <span>
            Page {page} / {lastPage} ({total})
          </span>
          <button
            className="btn-secondary"
            disabled={page >= lastPage}
            onClick={() => setPage((p) => p + 1)}
          >
            Suivant
          </button>
        </div>
      )}

      <Modal
        title={editing ? `Modifier — ${title}` : newLabel}
        open={modalOpen}
        size={modalSize}
        onClose={() => {
          setCreating(false);
          setEditing(null);
        }}
      >
        <CrudForm
          fields={fields}
          initial={editing ? toForm(editing) : createDefaults}
          submitting={save.isPending}
          onSubmit={submit}
          onCancel={() => {
            setCreating(false);
            setEditing(null);
          }}
        />
      </Modal>
    </section>
  );
}
