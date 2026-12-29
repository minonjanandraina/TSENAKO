import { useEffect, useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";

import { logout } from "@/auth/api";
import { useSession } from "@/auth/session";
import { APP_NAME } from "@/lib/brand";

import { BrandLogo } from "./BrandLogo";
import { NotificationBell } from "./NotificationBell";
import { SidebarNav } from "./SidebarNav";
import { Toaster } from "./Toast";

export function Layout() {
  const context = useSession((s) => s.context);
  const activeStoreId = useSession((s) => s.activeStoreId);
  const setActiveStore = useSession((s) => s.setActiveStore);
  const navigate = useNavigate();
  const location = useLocation();
  // Menu latéral repliable sur petit écran (tablette en boutique, téléphone).
  const [menuOpen, setMenuOpen] = useState(false);
  useEffect(() => setMenuOpen(false), [location.pathname]);

  async function onLogout() {
    await logout();
    navigate("/login", { replace: true });
  }

  const stores = context?.stores ?? [];

  return (
    <div className={`layout${menuOpen ? " menu-open" : ""}`}>
      <a href="#contenu" className="skip-link">
        Aller au contenu
      </a>
      <aside className="sidebar" id="menu-principal">
        <div className="brand">
          <span className="brand-badge">
            <BrandLogo variant="icon" />
          </span>
          {APP_NAME}
        </div>
        {!context?.mustChangePassword && <SidebarNav />}
      </aside>
      {menuOpen && (
        <div className="menu-backdrop" onClick={() => setMenuOpen(false)} aria-hidden="true" />
      )}
      <div className="main">
        <header className="topbar">
          <button
            className="menu-toggle btn-secondary"
            aria-controls="menu-principal"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((o) => !o)}
          >
            Menu
          </button>
          <span className="topbar-company">{context?.company.name}</span>
          {stores.length > 1 && (
            <label className="topbar-store">
              <span className="sr-only">Point de vente actif</span>
              <select
                value={activeStoreId ?? ""}
                onChange={(e) => setActiveStore(Number(e.target.value))}
                title="Point de vente actif (ventes, caisse)"
              >
                {stores.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <span className="spacer" />
          <NotificationBell />
          <Link to="/password" className="topbar-user" title="Changer mon mot de passe">
            {context?.user.username}
          </Link>
          <button className="btn-secondary" onClick={onLogout}>
            Déconnexion
          </button>
        </header>
        <main className="content" id="contenu" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
      <Toaster />
    </div>
  );
}
