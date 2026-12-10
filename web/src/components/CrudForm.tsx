// Formulaire piloté par un schéma de champs — mutualise la saisie des référentiels.
// Types de champ adaptés au domaine : argent = entier d'Ariary (RG-M1, aucune décimale),
// quantité ≤ 3 décimales (RG-M11). La validation ici est un confort de saisie ; le serveur
// tranche (§décisions front).
import { type ReactNode, useState } from "react";

import { parseAriary } from "@/lib/money";

export interface FieldOption {
  value: string | number;
  label: string;
}

export interface FieldSpec {
  name: string;
  label: string;
  type: "text" | "tel" | "number" | "money" | "quantity" | "date" | "select" | "checkbox";
  required?: boolean;
  placeholder?: string;
  options?: FieldOption[];
  help?: string;
  /** Section de la fiche (ex. « Identification », « Tarifs ») : les champs d'un même groupe sont
   *  réunis sous un titre, les sections disposées en grille comme dans un ERP. */
  group?: string;
}

export type FormValues = Record<string, string | number | boolean | undefined>;

interface CrudFormProps {
  fields: FieldSpec[];
  initial?: FormValues;
  submitting?: boolean;
  submitLabel?: string;
  onSubmit: (values: FormValues) => void;
  onCancel: () => void;
  /** Contenu ajouté sous les champs, avant les boutons (ex. sélecteur de photo). Si les champs
   *  sont groupés, il prend place dans la grille des sections. */
  children?: ReactNode;
}

function initString(spec: FieldSpec, initial?: FormValues): string {
  const v = initial?.[spec.name];
  if (v === undefined || v === null) return "";
  return String(v);
}

export function CrudForm({
  fields,
  initial,
  submitting,
  submitLabel = "Enregistrer",
  onSubmit,
  onCancel,
  children,
}: CrudFormProps) {
  const [text, setText] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      fields.filter((f) => f.type !== "checkbox").map((f) => [f.name, initString(f, initial)]),
    ),
  );
  const [checks, setChecks] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(
      fields.filter((f) => f.type === "checkbox").map((f) => [f.name, Boolean(initial?.[f.name])]),
    ),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});

  function buildValues(): { values: FormValues; errors: Record<string, string> } {
    const values: FormValues = {};
    const errs: Record<string, string> = {};
    for (const spec of fields) {
      if (spec.type === "checkbox") {
        values[spec.name] = checks[spec.name];
        continue;
      }
      const raw = (text[spec.name] ?? "").trim();
      if (raw === "") {
        if (spec.required) errs[spec.name] = "Champ obligatoire.";
        continue; // champ optionnel vide → non envoyé
      }
      if (spec.type === "money") {
        values[spec.name] = parseAriary(raw);
      } else if (spec.type === "number" || spec.type === "quantity") {
        const n = Number(raw.replace(",", "."));
        if (!Number.isFinite(n) || n < 0) errs[spec.name] = "Nombre positif attendu.";
        else values[spec.name] = n;
      } else if (spec.type === "select") {
        const opt = spec.options?.find((o) => String(o.value) === raw);
        values[spec.name] = typeof opt?.value === "number" ? opt.value : raw;
      } else {
        values[spec.name] = raw;
      }
    }
    return { values, errors: errs };
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const { values, errors: errs } = buildValues();
    setErrors(errs);
    if (Object.keys(errs).length > 0) return;
    onSubmit(values);
  }

  const renderField = (spec: FieldSpec) => (
    <label key={spec.name} className="field">
      <span className="field-label">
        {spec.label}
        {spec.required && <span className="req"> *</span>}
      </span>
      {spec.type === "select" ? (
        <select
          value={text[spec.name] ?? ""}
          onChange={(e) => setText((s) => ({ ...s, [spec.name]: e.target.value }))}
        >
          <option value="">—</option>
          {spec.options?.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      ) : spec.type === "checkbox" ? (
        <input
          type="checkbox"
          className="checkbox"
          checked={checks[spec.name] ?? false}
          onChange={(e) => setChecks((s) => ({ ...s, [spec.name]: e.target.checked }))}
        />
      ) : (
        <input
          type={spec.type === "date" ? "date" : spec.type === "tel" ? "tel" : "text"}
          inputMode={
            spec.type === "money" || spec.type === "number"
              ? "numeric"
              : spec.type === "quantity"
                ? "decimal"
                : undefined
          }
          placeholder={spec.placeholder}
          value={text[spec.name] ?? ""}
          onChange={(e) => setText((s) => ({ ...s, [spec.name]: e.target.value }))}
        />
      )}
      {spec.help && <span className="field-help">{spec.help}</span>}
      {errors[spec.name] && <span className="field-error">{errors[spec.name]}</span>}
    </label>
  );

  // Champs groupés → sections titrées (ordre d'apparition) ; sinon colonne simple.
  const grouped = fields.some((f) => f.group);
  const sections: { title: string; fields: FieldSpec[] }[] = [];
  for (const spec of fields) {
    const title = spec.group ?? "";
    const section = sections.find((s) => s.title === title);
    if (section) section.fields.push(spec);
    else sections.push({ title, fields: [spec] });
  }

  return (
    <form className="crud-form" onSubmit={handleSubmit} noValidate>
      {grouped ? (
        <div className="form-sections">
          {sections.map((s) => (
            <fieldset key={s.title} className="form-section">
              {s.title && <legend>{s.title}</legend>}
              {s.fields.map(renderField)}
            </fieldset>
          ))}
          {children}
        </div>
      ) : (
        <>
          {fields.map(renderField)}
          {children}
        </>
      )}
      <div className="form-actions">
        <button type="button" className="btn-secondary" onClick={onCancel} disabled={submitting}>
          Annuler
        </button>
        <button type="submit" disabled={submitting}>
          {submitting ? "Enregistrement…" : submitLabel}
        </button>
      </div>
    </form>
  );
}
