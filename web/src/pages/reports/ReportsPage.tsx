import { useMutation, useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { useSearchParams } from "react-router-dom";

import { useSession } from "@/auth/session";
import { DataTable } from "@/components/DataTable";
import { MoneyDisplay } from "@/components/MoneyDisplay";
import { StatusBadge } from "@/components/StatusBadge";
import { errorMessage } from "@/lib/errors";
import { useList } from "@/lib/hooks";
import {
  type ExpensesReport,
  type MarginReport,
  type ReportData,
  type ReportFilter,
  type ReportName,
  type ReportParams,
  REPORTS,
  reports,
  type SalesReport,
  saveBlob,
} from "@/lib/reports";
import { products, today } from "@/lib/resources";
import type { StockRow } from "@/lib/stock";
import { useToast } from "@/lib/toast";
import type { CashReport } from "@/lib/treasury";

const qty = (n: number) => n.toLocaleString("fr-FR", { maximumFractionDigits: 3 });
const money = (n: number | null | undefined) => (n != null ? <MoneyDisplay amount={n} /> : "—");

/** Rapports (§13.11 / conception §5.12) : un onglet par rapport (porté par l'URL `?r=`), les
 *  filtres que le serveur accepte pour ce rapport, et l'export CSV avec les mêmes filtres.
 *  Tous les agrégats viennent du serveur : l'écran n'additionne rien lui-même. */
export function ReportsPage() {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const current = REPORTS.find((r) => r.name === params.get("r")) ?? REPORTS[0];
  const [filters, setFilters] = useState<ReportParams>({});

  // On n'envoie que les filtres pris en charge par le rapport courant.
  const active: ReportParams = Object.fromEntries(
    current.filters.filter((f) => filters[f]).map((f) => [f, filters[f]]),
  );

  const data = useQuery({
    queryKey: ["report", current.name, active],
    queryFn: () => reports.get(current.name, active),
  });

  const exportCsv = useMutation({
    mutationFn: () => reports.exportCsv(current.name, active),
    onSuccess: (blob) => {
      saveBlob(blob, `${current.name}-${today()}.csv`);
      toast.success("Export CSV téléchargé.");
    },
    onError: (e) => toast.error(errorMessage(e)),
  });

  const select = (name: ReportName) =>
    setParams(
      (p) => {
        p.set("r", name);
        return p;
      },
      { replace: true },
    );

  return (
    <section>
      <div className="page-header">
        <h1>Rapports</h1>
        <button onClick={() => exportCsv.mutate()} disabled={exportCsv.isPending}>
          Exporter en CSV
        </button>
      </div>

      <div className="tabs" role="tablist" style={{ flexWrap: "wrap" }}>
        {REPORTS.map((r) => (
          <button
            key={r.name}
            role="tab"
            aria-selected={current.name === r.name}
            className={current.name === r.name ? "tab active" : "tab"}
            onClick={() => select(r.name)}
          >
            {r.label}
          </button>
        ))}
      </div>

      <Filters
        filters={current.filters}
        values={filters}
        onChange={(f, v) => setFilters((prev) => ({ ...prev, [f]: v }))}
      />

      {data.error ? (
        <div className="error-banner" role="alert">
          {errorMessage(data.error)}
        </div>
      ) : (
        <ReportBody name={current.name} data={data.data} isLoading={data.isLoading} />
      )}
    </section>
  );
}

function Filters({
  filters,
  values,
  onChange,
}: {
  filters: ReportFilter[];
  values: ReportParams;
  onChange: (f: ReportFilter, v: string) => void;
}) {
  const context = useSession((s) => s.context);
  const productList = useList(products, { page: 1 });
  if (filters.length === 0) return null;

  const date = (f: ReportFilter, label: string) => (
    <label className="field" key={f}>
      <span className="field-label">{label}</span>
      <input type="date" value={values[f] ?? ""} onChange={(e) => onChange(f, e.target.value)} />
    </label>
  );
  const choice = (
    f: ReportFilter,
    label: string,
    all: string,
    options: { id: number; name: string | null }[],
  ) => (
    <label className="field" key={f}>
      <span className="field-label">{label}</span>
      <select value={values[f] ?? ""} onChange={(e) => onChange(f, e.target.value)}>
        <option value="">{all}</option>
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.name ?? `#${o.id}`}
          </option>
        ))}
      </select>
    </label>
  );

  const render: Record<ReportFilter, () => ReactNode> = {
    from: () => date("from", "Du"),
    to: () => date("to", "Au"),
    date: () => date("date", "Ancienneté au"),
    storeId: () => choice("storeId", "Point de vente", "Tous", context?.stores ?? []),
    storageId: () => choice("storageId", "Dépôt", "Tous", context?.storages ?? []),
    productId: () => choice("productId", "Produit", "Tous", productList.data?.results ?? []),
  };

  return (
    <div className="report-filters" aria-label="Filtres">
      {filters.map((f) => render[f]())}
    </div>
  );
}

function ReportBody({
  name,
  data,
  isLoading,
}: {
  name: ReportName;
  data: ReportData[ReportName] | undefined;
  isLoading: boolean;
}) {
  if (isLoading || !data) return <p>Chargement…</p>;
  switch (name) {
    case "sales":
      return <SalesBody r={data as SalesReport} />;
    case "margin":
      return <MarginBody r={data as MarginReport} />;
    case "stock":
      return <StockBody r={data as ReportData["stock"]} />;
    case "cash":
      return <CashBody r={data as CashReport} />;
    case "receivables":
      return <ReceivablesBody r={data as ReportData["receivables"]} />;
    case "payables":
      return <PayablesBody r={data as ReportData["payables"]} />;
    case "expenses":
      return <ExpensesBody r={data as ExpensesReport} />;
  }
}

function Tiles({ items }: { items: [string, ReactNode][] }) {
  return (
    <div className="tiles">
      {items.map(([label, value]) => (
        <div className="tile" key={label}>
          <div className="tile-label">{label}</div>
          <div className="tile-value">{value}</div>
        </div>
      ))}
    </div>
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="doc-section">
      <h2>{title}</h2>
      {children}
    </div>
  );
}

function SalesBody({ r }: { r: SalesReport }) {
  return (
    <>
      <Tiles
        items={[
          ["Nombre de ventes", String(r.count)],
          ["Chiffre d'affaires", <MoneyDisplay key="t" amount={r.total} />],
        ]}
      />
      <Section title="Par point de vente">
        <DataTable
          rows={r.byStore}
          rowKey={(x) => x.storeId}
          emptyLabel="Aucune vente sur la période."
          columns={[
            { key: "storeName", header: "Point de vente" },
            { key: "count", header: "Ventes", align: "right" },
            { key: "total", header: "Total", align: "right", render: (x) => money(x.total) },
          ]}
        />
      </Section>
      <Section title="Par vendeur">
        <DataTable
          rows={r.bySeller}
          rowKey={(x) => x.sellerId}
          emptyLabel="Aucune vente sur la période."
          columns={[
            {
              key: "sellerName",
              header: "Vendeur",
              render: (x) => x.sellerName ?? `#${x.sellerId}`,
            },
            { key: "count", header: "Ventes", align: "right" },
            { key: "total", header: "Total", align: "right", render: (x) => money(x.total) },
          ]}
        />
      </Section>
      <Section title="Par produit">
        <DataTable
          rows={r.byProduct}
          rowKey={(x) => x.productId}
          emptyLabel="Aucune ligne vendue."
          columns={[
            {
              key: "productName",
              header: "Produit",
              render: (x) => x.productName ?? `#${x.productId}`,
            },
            { key: "quantity", header: "Quantité", align: "right", render: (x) => qty(x.quantity) },
            { key: "total", header: "Total", align: "right", render: (x) => money(x.total) },
          ]}
        />
      </Section>
    </>
  );
}

function MarginBody({ r }: { r: MarginReport }) {
  return (
    <>
      <p className="muted">Ventes livrées uniquement, coût au CMUP figé à la vente (RG-V12).</p>
      <Tiles
        items={[
          ["Chiffre d'affaires", <MoneyDisplay key="r" amount={r.totalRevenue} />],
          ["Coût des ventes", <MoneyDisplay key="c" amount={r.totalCost} />],
          ["Marge", <MoneyDisplay key="m" amount={r.totalMargin} />],
        ]}
      />
      <Section title="Par produit">
        <DataTable
          rows={r.byProduct}
          rowKey={(x) => x.productId}
          emptyLabel="Aucune vente livrée sur la période."
          columns={[
            {
              key: "productName",
              header: "Produit",
              render: (x) => x.productName ?? `#${x.productId}`,
            },
            { key: "revenue", header: "CA", align: "right", render: (x) => money(x.revenue) },
            { key: "cost", header: "Coût", align: "right", render: (x) => money(x.cost) },
            { key: "margin", header: "Marge", align: "right", render: (x) => money(x.margin) },
          ]}
        />
      </Section>
    </>
  );
}

function StockBody({ r }: { r: ReportData["stock"] }) {
  return (
    <>
      <Tiles
        items={[
          ["Valorisation (CMUP)", <MoneyDisplay key="v" amount={r.totalValuation} />],
          ["Sous le seuil", String(r.belowThreshold.length)],
        ]}
      />
      <Section title="Stock par dépôt">
        <DataTable<StockRow>
          rows={r.results}
          rowKey={(x) => `${x.storageId}-${x.productId}`}
          emptyLabel="Aucun stock."
          columns={[
            {
              key: "productName",
              header: "Produit",
              render: (x) => x.productName ?? `#${x.productId}`,
            },
            {
              key: "storageName",
              header: "Dépôt",
              render: (x) => x.storageName ?? `#${x.storageId}`,
            },
            { key: "quantity", header: "Quantité", align: "right", render: (x) => qty(x.quantity) },
            {
              key: "avgCost",
              header: "CMUP",
              align: "right",
              render: (x) => x.avgCost.toLocaleString("fr-FR", { maximumFractionDigits: 2 }),
            },
            {
              key: "valuation",
              header: "Valeur",
              align: "right",
              render: (x) => money(x.valuation),
            },
          ]}
        />
      </Section>
    </>
  );
}

function CashBody({ r }: { r: CashReport }) {
  const coffreTotal = r.coffres.reduce((s, c) => s + c.cash + c.mobileMoney + c.bank, 0);
  return (
    <>
      <Tiles
        items={[
          ["Soldes coffres", <MoneyDisplay key="c" amount={coffreTotal} />],
          ["Écarts de caisse cumulés", <MoneyDisplay key="d" amount={r.totalDifference} />],
        ]}
      />
      <Section title="Sessions de caisse">
        <DataTable
          rows={r.sessions}
          emptyLabel="Aucune session."
          columns={[
            { key: "id", header: "Session", render: (s) => `#${s.id}` },
            { key: "status", header: "Statut", render: (s) => <StatusBadge status={s.status} /> },
            {
              key: "theoretical",
              header: "Théorique",
              align: "right",
              render: (s) => money(s.theoretical),
            },
            { key: "counted", header: "Compté", align: "right", render: (s) => money(s.counted) },
            {
              key: "difference",
              header: "Écart",
              align: "right",
              render: (s) => money(s.difference),
            },
          ]}
        />
      </Section>
    </>
  );
}

const AGING: [keyof ReportData["receivables"]["aging"], string][] = [
  ["d0_30", "0–30 j"],
  ["d31_60", "31–60 j"],
  ["d61_90", "61–90 j"],
  ["d90_plus", "+ de 90 j"],
];

function ReceivablesBody({ r }: { r: ReportData["receivables"] }) {
  return (
    <>
      <Tiles
        items={[
          ["Encours total", <MoneyDisplay key="t" amount={r.total} />],
          ...AGING.map(
            ([k, label]) =>
              [label, <MoneyDisplay key={k} amount={r.aging[k]} />] as [string, ReactNode],
          ),
        ]}
      />
      <Section title="Par client">
        <DataTable
          rows={r.customers}
          rowKey={(x) => x.customerId}
          emptyLabel="Aucun encours."
          columns={[
            { key: "name", header: "Client" },
            {
              key: "outstanding",
              header: "Encours",
              align: "right",
              render: (x) => money(x.outstanding),
            },
          ]}
        />
      </Section>
    </>
  );
}

function PayablesBody({ r }: { r: ReportData["payables"] }) {
  return (
    <>
      <Tiles items={[["Dette totale", <MoneyDisplay key="t" amount={r.total} />]]} />
      <Section title="Par fournisseur">
        <DataTable
          rows={r.suppliers}
          rowKey={(x) => x.supplierId}
          emptyLabel="Aucune dette fournisseur."
          columns={[
            { key: "name", header: "Fournisseur" },
            { key: "debt", header: "Dette", align: "right", render: (x) => money(x.debt) },
          ]}
        />
      </Section>
    </>
  );
}

function ExpensesBody({ r }: { r: ExpensesReport }) {
  return (
    <>
      <p className="muted">Dépenses validées uniquement, comparées au budget mensuel (RG-D4).</p>
      <Tiles items={[["Total des dépenses", <MoneyDisplay key="t" amount={r.total} />]]} />
      <Section title="Par catégorie">
        <DataTable
          rows={r.byCategory}
          rowKey={(x) => x.categoryId}
          emptyLabel="Aucune dépense validée sur la période."
          columns={[
            {
              key: "name",
              header: "Catégorie",
              render: (x) => (
                <>
                  {x.name}
                  {x.overBudget && <span className="badge badge-low">budget dépassé</span>}
                </>
              ),
            },
            { key: "total", header: "Dépensé", align: "right", render: (x) => money(x.total) },
            {
              key: "monthlyBudget",
              header: "Budget mensuel",
              align: "right",
              render: (x) => money(x.monthlyBudget),
            },
          ]}
        />
      </Section>
    </>
  );
}
