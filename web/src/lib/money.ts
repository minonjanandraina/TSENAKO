// Argent = entier d'Ariary (RG-M1). Aucune décimale, aucune arithmétique fractionnaire ici :
// les totaux de référence viennent du serveur. Le web ne fait que formater / estimer.

const AR = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 0 });

/** Formate un entier d'Ariary : 12500 → "12 500 Ar". */
export function formatAriary(amount: number): string {
  return `${AR.format(Math.round(amount))} Ar`;
}

/** Parse une saisie utilisateur en entier d'Ariary (espaces/points de milliers tolérés). */
export function parseAriary(input: string): number {
  const digits = input.replace(/[^\d-]/g, "");
  const value = Number.parseInt(digits || "0", 10);
  return Number.isFinite(value) ? value : 0;
}

/** Estimation d'affichage d'une ligne (le montant réel est renvoyé par l'API). */
export function estimateLine(quantity: number, unitPrice: number): number {
  return Math.round(quantity * unitPrice);
}
