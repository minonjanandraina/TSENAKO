import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";

import { can, useSession } from "@/auth/session";
import { ErrorBanner } from "@/components/ErrorBanner";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { NOTIFICATIONS_KEY, notifications } from "@/lib/notifications";
import { reports } from "@/lib/reports";
import { today } from "@/lib/resources";

/** Tableau de bord (conception §5.2) : indicateurs du jour calculés par le serveur
 *  (`/reports/dashboard`, PRO/GER). Chaque tuile mène à l'écran de détail. Les autres rôles,
 *  qui arrivent aussi ici après connexion, voient un accueil et leurs notifications. */
export function DashboardPage() {
  const context = useSession((s) => s.context);
  const canSee = can(context?.privileges, "report.view");

  return (
    <section>
      <h1>Tableau de bord</h1>
      <p className="muted">
        {context?.company.name} — {context?.user.username}
      </p>
      {canSee ? <Indicators /> : <Welcome />}
    </section>
  );
}

function Indicators() {
  const [day, setDay] = useState(today());
  const { data, error, isLoading } = useQuery({
    queryKey: ["dashboard", day],
    queryFn: () => reports.dashboard(day),
  });

  return (
    <>
      <label className="field field-inline" style={{ marginBottom: 12 }}>
        <span className="field-label">Jour</span>
        <input
          type="date"
          value={day}
          max={today()}
          onChange={(e) => setDay(e.target.value || today())}
        />
      </label>
      <ErrorBanner error={error} />
      {isLoading && <p>Chargement…</p>}
      {data && (
        <div className="tiles">
          <Tile to="/reports?r=sales" label="Ventes du jour" value={String(data.sales.count)} />
          <Tile to="/reports?r=sales" label="Total ventes" money={data.sales.total} />
          <Tile to="/reports?r=margin" label="Marge (ventes livrées)" money={data.sales.margin} />
          <Tile
            to="/cash"
            label={`Caisse (${data.cash.openSessions} session${data.cash.openSessions > 1 ? "s" : ""} ouverte${data.cash.openSessions > 1 ? "s" : ""})`}
            money={data.cash.registerCash}
          />
          <Tile to="/treasury" label="Coffre (espèces)" money={data.cash.coffreCash} />
          <Tile
            to="/stock?low=1"
            label="Alertes stock bas"
            value={String(data.alerts.lowStock)}
            alert={data.alerts.lowStock > 0}
          />
          <Tile
            to="/notifications"
            label="Notifications non lues"
            value={String(data.alerts.unreadNotifications)}
            alert={data.alerts.unreadNotifications > 0}
          />
        </div>
      )}
    </>
  );
}

function Welcome() {
  const { data } = useQuery({
    queryKey: [...NOTIFICATIONS_KEY, "unread"],
    queryFn: () => notifications.list({ isRead: "0" }),
  });
  const unread = data?.unread ?? 0;
  return (
    <div className="tiles">
      <Tile
        to="/notifications"
        label="Notifications non lues"
        value={String(unread)}
        alert={unread > 0}
      />
    </div>
  );
}

function Tile({
  to,
  label,
  value,
  money,
  alert,
}: {
  to: string;
  label: string;
  value?: string;
  money?: number;
  alert?: boolean;
}) {
  return (
    <Link to={to} className={`tile tile-link${alert ? " tile-alert" : ""}`}>
      <div className="tile-label">{label}</div>
      <div className="tile-value">
        {money !== undefined ? <MoneyDisplay amount={money} /> : value}
      </div>
    </Link>
  );
}
