import type { ReactNode } from "react";

import { errorMessage } from "@/lib/errors";

export interface Column<T> {
  key: string;
  header: string;
  /** Rendu de cellule ; par défaut `row[key]` affiché tel quel. */
  render?: (row: T) => ReactNode;
  align?: "left" | "right";
}

interface DataTableProps<T> {
  columns: Column<T>[];
  rows: T[] | undefined;
  isLoading?: boolean;
  error?: unknown;
  /** Colonne d'actions en fin de ligne (éditer / supprimer…). */
  rowActions?: (row: T) => ReactNode;
  emptyLabel?: string;
  /** Clé React de chaque ligne (défaut : `row.id`). */
  rowKey?: (row: T) => string | number;
  /** Ligne cliquable (ex. ouvrir le détail d'un document). */
  onRowClick?: (row: T) => void;
}

/** Tableau générique gérant explicitement les états chargement / erreur / vide / données.
 *  Par défaut la clé de ligne est `row.id` ; fournir `rowKey` pour une autre clé primaire. */
export function DataTable<T extends object>({
  columns,
  rows,
  isLoading,
  error,
  rowActions,
  emptyLabel = "Aucun élément.",
  rowKey = (r) => (r as { id: number }).id,
  onRowClick,
}: DataTableProps<T>) {
  if (error) return <div className="error-banner" role="alert">{errorMessage(error)}</div>;

  return (
    <table className="data-table">
      <thead>
        <tr>
          {columns.map((c) => (
            <th key={c.key} className={c.align === "right" ? "col-right" : undefined}>
              {c.header}
            </th>
          ))}
          {rowActions && <th className="col-right">Actions</th>}
        </tr>
      </thead>
      <tbody>
        {isLoading && (
          <tr>
            <td colSpan={columns.length + (rowActions ? 1 : 0)}>Chargement…</td>
          </tr>
        )}
        {!isLoading && rows && rows.length === 0 && (
          <tr>
            <td colSpan={columns.length + (rowActions ? 1 : 0)} className="muted">
              {emptyLabel}
            </td>
          </tr>
        )}
        {!isLoading &&
          rows?.map((row) => (
            <tr
              key={rowKey(row)}
              className={onRowClick ? "row-clickable" : undefined}
              onClick={onRowClick ? () => onRowClick(row) : undefined}
            >
              {columns.map((c) => (
                <td key={c.key} className={c.align === "right" ? "col-right" : undefined}>
                  {c.render ? c.render(row) : String((row as Record<string, unknown>)[c.key] ?? "")}
                </td>
              ))}
              {rowActions && <td className="col-right row-actions">{rowActions(row)}</td>}
            </tr>
          ))}
      </tbody>
    </table>
  );
}
