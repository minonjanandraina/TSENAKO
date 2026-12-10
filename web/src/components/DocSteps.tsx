/** Frise du parcours d'un document à statut : étapes franchies, étape courante, étapes restantes.
 *  Rien n'est affiché si le statut est hors parcours (annulé, rejeté…). */
export function DocSteps({
  steps,
  status,
}: {
  steps: { status: string; label: string }[];
  status: string;
}) {
  const current = steps.findIndex((s) => s.status === status);
  if (current < 0) return null;
  return (
    <ol className="doc-steps" aria-label="Avancement">
      {steps.map((s, i) => (
        <li
          key={s.status}
          className={i < current ? "done" : i === current ? "current" : undefined}
          aria-current={i === current ? "step" : undefined}
        >
          {s.label}
        </li>
      ))}
    </ol>
  );
}
