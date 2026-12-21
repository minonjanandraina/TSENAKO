// Prix courant d'un produit côté écran (RG-P6) : version `ProductParameters` active couvrant
// aujourd'hui, la plus récente si plusieurs. Le serveur applique la même règle
// (`catalog.pricing.current_price`) et tranche toujours.
import { type ProductParameters, today } from "@/lib/resources";

/** Version de prix en vigueur aujourd'hui pour `productId`, ou `undefined`. */
export function currentPriceOf(
  rows: ProductParameters[],
  productId: number,
): ProductParameters | undefined {
  const day = today();
  return rows
    .filter(
      (p) =>
        p.product === productId &&
        p.isActive &&
        (!p.dateValidFrom || p.dateValidFrom <= day) &&
        (!p.dateValidTo || p.dateValidTo >= day),
    )
    .sort((a, b) => (b.dateValidFrom ?? "").localeCompare(a.dateValidFrom ?? "") || b.id - a.id)[0];
}
