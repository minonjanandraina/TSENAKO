// Référentiels du Sprint 1 : types de domaine (forme lue, camelCase §13.1) + clients CRUD.
// Les montants sont des entiers d'Ariary ; `minStock` et `initPrice` sont des décimaux (§4).
import { api } from "./api";
import { createResource, type Entity } from "./crud";

export interface ProductType extends Entity {
  name: string | null;
  code: string | null;
  parent: number | null;
  insertDate: string | null;
}

export interface Product extends Entity {
  name: string;
  code: string;
  unit: string; // PIECE | KG | M | L
  barcode: string | null;
  photo: string | null;
  minStock: number | null;
  productType: number;
  company: number;
  insertDate: string;
}

export interface ProductParameters extends Entity {
  product: number;
  initPrice: number | null;
  retailSalesAmount: number | null;
  retailPriceMax: number;
  wholesalePrice: number | null;
  dateValidFrom: string | null;
  dateValidTo: string | null;
  isActive: boolean;
  insertDate: string | null;
}

export interface Storage extends Entity {
  name: string;
  code: string;
  address: string;
  level: number;
  parent: number | null;
  company: number;
  insertDate: string | null;
}

export interface Store extends Entity {
  name: string;
  code: string;
  address: string;
  defaultStorage: number;
  company: number | null;
}

export interface Customer extends Entity {
  name: string;
  phone: string | null;
  creditLimit: number | null;
  company: number;
}

export interface Supplier extends Entity {
  name: string;
  phone: string | null;
  address: string | null;
  isActive: boolean;
  company: number;
}

export const productTypes = createResource<ProductType>("/product-types");
export const products = createResource<Product>("/products");
/** Lecture seule : un prix s'écrit via `productPrices.change` (version datée, RG-P6/P9). */
export const productParameters = createResource<ProductParameters>("/product-parameters");

/** Champs de prix d'un produit (obligatoires sauf le gros, RG-P7/P9). */
export interface PriceInput {
  initPrice: number;
  retailSalesAmount: number;
  retailPriceMax: number;
  wholesalePrice?: number | null;
}

export interface PriceHistory {
  current: number | null; // id de la version en vigueur aujourd'hui
  results: ProductParameters[]; // plus récente d'abord
}

/** Prix versionnés : historique et changement (clôt la version en cours, RG-P6). */
export const productPrices = {
  history: (productId: number) => api.get<PriceHistory>(`/products/${productId}/prices`),
  change: (productId: number, body: PriceInput & { effectiveDate?: string }) =>
    api.post<PriceHistory>(`/products/${productId}/prices`, body),
};
export const storages = createResource<Storage>("/storages");
export const stores = createResource<Store>("/stores");
export const customers = createResource<Customer>("/customers");
export const suppliers = createResource<Supplier>("/suppliers");

export const UNITS = [
  { value: "PIECE", label: "Pièce" },
  { value: "KG", label: "Kilogramme" },
  { value: "M", label: "Mètre" },
  { value: "L", label: "Litre" },
];

/** Date du jour au format `AAAA-MM-JJ` (pour `insertDate`, imposé non nul par le serveur). */
export function today(): string {
  return new Date().toISOString().slice(0, 10);
}
