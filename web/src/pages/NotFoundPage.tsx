import { Link } from "react-router-dom";

/** URL inconnue (lien périmé, faute de frappe) : message clair plutôt qu'un écran vide. */
export function NotFoundPage() {
  return (
    <section>
      <h1>Page introuvable</h1>
      <p>Cette adresse ne correspond à aucun écran.</p>
      <p>
        <Link to="/">Retour au tableau de bord</Link>
      </p>
    </section>
  );
}
