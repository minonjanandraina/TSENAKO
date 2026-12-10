import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { NOTIFICATIONS_KEY, notifications } from "@/lib/notifications";

/** Cloche de la barre du haut : compteur des notifications non lues, rafraîchi périodiquement
 *  (le web est en ligne, pas de push). Ouvre le centre de notifications. */
export function NotificationBell() {
  const { data } = useQuery({
    queryKey: [...NOTIFICATIONS_KEY, "unread"],
    queryFn: () => notifications.list({ isRead: "0" }),
    refetchInterval: 60_000,
  });
  const unread = data?.unread ?? 0;
  const label = unread > 0 ? `Notifications (${unread} non lues)` : "Notifications";

  return (
    <Link to="/notifications" className="bell" aria-label={label} title={label}>
      <span aria-hidden="true">🔔</span>
      {unread > 0 && (
        <span className="bell-count" aria-hidden="true">
          {unread > 99 ? "99+" : unread}
        </span>
      )}
    </Link>
  );
}
