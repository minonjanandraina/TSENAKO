import { type CSSProperties, useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";

import { usePrivileges } from "@/auth/session";

import { Icon } from "./Icon";
import { activeGroup, visibleNav } from "./nav";

/** Menu latéral en accordéon **exclusif** : un seul groupe ouvert à la fois — en développer un
 *  réduit les autres ; un second clic le réduit. Le groupe de la page courante s'ouvre tout seul
 *  (y compris en arrivant par un lien), pour que l'utilisateur voie toujours où il se trouve.
 *  Ouverture animée « rideau de tissu » (CSS) : le panneau reste monté pour pouvoir se replier
 *  en douceur, mais il est `inert` et masqué aux lecteurs d'écran quand il est fermé. */
export function SidebarNav() {
  const privileges = usePrivileges();
  const { pathname } = useLocation();
  const groups = visibleNav(privileges);
  const current = activeGroup(pathname, groups);

  const [open, setOpen] = useState<string | null>(current ?? null);
  useEffect(() => {
    if (current) setOpen(current);
  }, [current]);

  const toggle = (label: string) => setOpen((prev) => (prev === label ? null : label));

  return (
    <nav aria-label="Menu principal">
      {groups.map((group) => {
        const isOpen = open === group.label;
        const listId = `nav-${group.label.normalize("NFD").replace(/[^\w]/g, "")}`;
        return (
          <div
            key={group.label}
            className={`nav-group${isOpen ? " open" : ""}${group.label === current ? " current" : ""}`}
          >
            <button
              type="button"
              className="nav-group-title"
              aria-expanded={isOpen}
              aria-controls={listId}
              onClick={() => toggle(group.label)}
            >
              <Icon name={group.icon} size={16} />
              <span className="nav-group-label">{group.label}</span>
              <span className="nav-chevron">
                <Icon name="chevron" size={14} />
              </span>
            </button>
            <div
              className="nav-group-panel"
              aria-hidden={!isOpen}
              // React 18 ne connaît pas encore `inert` : attribut passé tel quel (chaîne vide).
              {...(isOpen ? {} : { inert: "" })}
            >
              <div id={listId} role="group" aria-label={group.label} className="nav-group-items">
                {group.items.map((item, i) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    tabIndex={isOpen ? undefined : -1}
                    style={{ "--i": i } as CSSProperties}
                  >
                    <Icon name={item.icon} />
                    {item.label}
                  </NavLink>
                ))}
              </div>
            </div>
          </div>
        );
      })}
    </nav>
  );
}
