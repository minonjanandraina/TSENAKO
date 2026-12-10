import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router-dom";

import { DataTable } from "@/components/DataTable";
import { errorMessage } from "@/lib/errors";
import {
  type Notification,
  NOTIFICATION_LABEL,
  NOTIFICATIONS_KEY,
  type NotificationType,
  notifications,
  notificationTarget,
} from "@/lib/notifications";
import { useToast } from "@/lib/toast";

type ReadFilter = "unread" | "all";

const formatDateTime = (iso: string) =>
  new Date(iso).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });

const typeLabel = (type: string) => NOTIFICATION_LABEL[type as NotificationType] ?? type;

/** Centre de notifications (§13.11) : non lues / toutes, filtre par type, marquer lue,
 *  tout marquer lu, ouvrir l'écran concerné (qui marque la notification lue). */
export function NotificationsPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const toast = useToast();
  const [filter, setFilter] = useState<ReadFilter>("unread");
  const [type, setType] = useState("");

  const list = useQuery({
    queryKey: [...NOTIFICATIONS_KEY, filter, type],
    queryFn: () =>
      notifications.list({
        isRead: filter === "unread" ? "0" : undefined,
        type: type || undefined,
      }),
  });
  const unread = list.data?.unread ?? 0;

  const refresh = () => {
    qc.invalidateQueries({ queryKey: NOTIFICATIONS_KEY });
    qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
  const read = useMutation({
    mutationFn: (id: number) => notifications.read(id),
    onSuccess: refresh,
    onError: (e) => toast.error(errorMessage(e)),
  });
  const readAll = useMutation({
    mutationFn: () => notifications.readAll(),
    onSuccess: (r) => {
      toast.success(
        r.markedRead > 1
          ? `${r.markedRead} notifications marquées comme lues.`
          : "Notifications marquées comme lues.",
      );
      refresh();
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  function open(n: Notification) {
    const target = notificationTarget(n);
    if (!n.isRead) read.mutate(n.id);
    if (target) navigate(target);
  }

  return (
    <section>
      <div className="page-header">
        <h1>Notifications</h1>
        <button
          className="btn-secondary"
          disabled={unread === 0 || readAll.isPending}
          onClick={() => readAll.mutate()}
        >
          Tout marquer comme lu
        </button>
      </div>

      <div className="row-inline" style={{ marginBottom: 12, flexWrap: "wrap" }}>
        <div className="segmented" role="group" aria-label="Filtre de lecture">
          {(
            [
              ["unread", `Non lues (${unread})`],
              ["all", "Toutes"],
            ] as const
          ).map(([value, label]) => (
            <button
              key={value}
              className={filter === value ? "seg active" : "seg"}
              aria-pressed={filter === value}
              onClick={() => setFilter(value)}
            >
              {label}
            </button>
          ))}
        </div>
        <label className="field field-inline">
          <span className="field-label">Type</span>
          <select value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">Tous</option>
            {Object.entries(NOTIFICATION_LABEL).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>

      <DataTable<Notification>
        rows={list.data?.results}
        isLoading={list.isLoading}
        error={list.error}
        emptyLabel={filter === "unread" ? "Aucune notification non lue." : "Aucune notification."}
        columns={[
          { key: "createdAt", header: "Date", render: (n) => formatDateTime(n.createdAt) },
          {
            key: "type",
            header: "Type",
            render: (n) => <span className="badge">{typeLabel(n.type)}</span>,
          },
          {
            key: "title",
            header: "Notification",
            render: (n) => (
              <div className={n.isRead ? "muted" : undefined}>
                {n.isRead ? n.title : <strong>{n.title}</strong>}
                {n.message && <div className="field-help">{n.message}</div>}
              </div>
            ),
          },
        ]}
        rowActions={(n) => (
          <span className="row-actions">
            {notificationTarget(n) && (
              <button className="btn-link" onClick={() => open(n)}>
                Ouvrir
              </button>
            )}
            {!n.isRead && (
              <button
                className="btn-link"
                aria-label={`Marquer « ${n.title ?? typeLabel(n.type)} » comme lue`}
                onClick={() => read.mutate(n.id)}
              >
                Marquer lue
              </button>
            )}
          </span>
        )}
      />
    </section>
  );
}
