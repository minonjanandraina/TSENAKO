// Aides de saisie partagées par les écrans Réappro, Inventaire et Achats.
import { useQuery } from "@tanstack/react-query";

import { stock } from "@/lib/stock";

/** Stock courant d'un dépôt, indexé par produit (lecture seule, `GET /stocks?storageId=`).
 *  Sert d'**indication** à la saisie : le serveur refait ses contrôles (RG-S6, RG-S8). */
export function useStockMap(storageId: number | "" | null | undefined) {
  const query = useQuery({
    queryKey: ["stocks", storageId],
    queryFn: () => stock.current({ storageId: Number(storageId) }),
    enabled: !!storageId,
  });
  const map = new Map<number, number>();
  const cost = new Map<number, number>(); // CMUP courant (Stock.avgCost)
  for (const r of query.data?.results ?? []) {
    map.set(r.productId, r.quantity);
    cost.set(r.productId, r.avgCost);
  }
  return { map, cost, isFetched: query.isFetched };
}

/** Saisie d'une quantité décimale (virgule acceptée). */
export function parseQty(value: string): number {
  return Number(value.replace(",", ".")) || 0;
}
