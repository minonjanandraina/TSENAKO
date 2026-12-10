import { Navigate, Outlet, useLocation } from "react-router-dom";

import { useSession } from "@/auth/session";

/** Route protégée : redirige vers /login si non authentifié (ou session expirée), en
 *  mémorisant la page demandée pour y revenir après reconnexion ; vers /password tant qu'un
 *  changement de mot de passe est imposé. */
export function ProtectedRoute() {
  const access = useSession((s) => s.access);
  const mustChange = useSession((s) => Boolean(s.context?.mustChangePassword));
  const location = useLocation();
  if (!access) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  }
  // Mot de passe réinitialisé par l'administrateur : seul l'écran de changement répond.
  if (mustChange && location.pathname !== "/password") {
    return <Navigate to="/password" replace />;
  }
  return <Outlet />;
}
