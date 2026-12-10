import { type FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";

import { changePassword } from "@/auth/api";
import { useSession } from "@/auth/session";
import { ErrorBanner } from "@/components/ErrorBanner";
import { useToast } from "@/lib/toast";

const MIN_PASSWORD = 8;

/** Changer son mot de passe. Imposé (seul écran accessible) après une réinitialisation par
 *  l'administrateur, tant que `mustChangePassword` est vrai. */
export function ChangePasswordPage() {
  const forced = useSession((s) => Boolean(s.context?.mustChangePassword));
  const navigate = useNavigate();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (next.length < MIN_PASSWORD) {
      setError(new Error(`Nouveau mot de passe : ${MIN_PASSWORD} caractères minimum.`));
      return;
    }
    if (next !== confirm) {
      setError(new Error("Les deux nouveaux mots de passe ne correspondent pas."));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await changePassword(current, next);
      toast.success("Mot de passe modifié.");
      navigate("/", { replace: true });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section>
      <h1>Changer mon mot de passe</h1>
      {forced && (
        <p role="alert" className="error-banner">
          Votre mot de passe a été réinitialisé par l'administrateur : choisissez-en un nouveau pour
          continuer.
        </p>
      )}
      <form className="crud-form admin-form" onSubmit={onSubmit}>
        <ErrorBanner error={error} />
        <label className="field">
          <span className="field-label">
            {forced ? "Mot de passe provisoire" : "Mot de passe actuel"}
          </span>
          <input
            type="password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
            autoComplete="current-password"
            autoFocus
          />
        </label>
        <label className="field">
          <span className="field-label">Nouveau mot de passe</span>
          <input
            type="password"
            value={next}
            onChange={(e) => setNext(e.target.value)}
            autoComplete="new-password"
          />
          <span className="field-help">
            {MIN_PASSWORD} caractères minimum, différent de l'actuel.
          </span>
        </label>
        <label className="field">
          <span className="field-label">Confirmer le nouveau mot de passe</span>
          <input
            type="password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            autoComplete="new-password"
          />
        </label>
        <div className="form-actions">
          <button type="submit" disabled={busy || !current || !next || !confirm}>
            Enregistrer
          </button>
        </div>
      </form>
    </section>
  );
}
