import { createBrowserRouter } from "react-router-dom";

import { Layout } from "@/components/Layout";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { ActivatePage } from "@/pages/ActivatePage";
import { ChangePasswordPage } from "@/pages/ChangePasswordPage";
import { AccountingPage } from "@/pages/accounting/AccountingPage";
import { AdminPage } from "@/pages/admin/AdminPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { LoginPage } from "@/pages/LoginPage";
import { NotificationsPage } from "@/pages/NotificationsPage";
import { ForgotPasswordPage } from "@/pages/ForgotPasswordPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { ResetPasswordPage } from "@/pages/ResetPasswordPage";
import { SignupPage } from "@/pages/SignupPage";
import { ReportsPage } from "@/pages/reports/ReportsPage";
import { NewReplenishmentPage } from "@/pages/stock/NewReplenishmentPage";
import { NewStockCountPage } from "@/pages/stock/NewStockCountPage";
import { NewTransferPage } from "@/pages/stock/NewTransferPage";
import { ReplenishmentDetailPage } from "@/pages/stock/ReplenishmentDetailPage";
import { ReplenishmentsPage } from "@/pages/stock/ReplenishmentsPage";
import { StockCountDetailPage } from "@/pages/stock/StockCountDetailPage";
import { StockCountsPage } from "@/pages/stock/StockCountsPage";
import { StockPage } from "@/pages/stock/StockPage";
import { TransferDetailPage } from "@/pages/stock/TransferDetailPage";
import { TransfersPage } from "@/pages/stock/TransfersPage";
import { NewPurchasePage } from "@/pages/purchases/NewPurchasePage";
import { PayablesPage } from "@/pages/purchases/PayablesPage";
import { PurchaseDetailPage } from "@/pages/purchases/PurchaseDetailPage";
import { PurchasesPage } from "@/pages/purchases/PurchasesPage";
import { CashPage } from "@/pages/pos/CashPage";
import { NewSalePage } from "@/pages/pos/NewSalePage";
import { ReceivablesPage } from "@/pages/pos/ReceivablesPage";
import { SaleDetailPage } from "@/pages/pos/SaleDetailPage";
import { SaleReturnsPage } from "@/pages/pos/SaleReturnsPage";
import { SalesPage } from "@/pages/pos/SalesPage";
import { CategoriesPage } from "@/pages/referentials/CategoriesPage";
import { CustomersPage } from "@/pages/referentials/CustomersPage";
import { PlacesPage } from "@/pages/referentials/PlacesPage";
import { ProductsPage } from "@/pages/referentials/ProductsPage";
import { SuppliersPage } from "@/pages/referentials/SuppliersPage";
import { ExpenseCategoriesPage } from "@/pages/treasury/ExpenseCategoriesPage";
import { ExpensesPage } from "@/pages/treasury/ExpensesPage";
import { TreasuryPage } from "@/pages/treasury/TreasuryPage";

export const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  // Lien d'activation reçu par email (public).
  { path: "/activate", element: <ActivatePage /> },
  // Inscription gratuite d'une entreprise (public, RG-X14).
  { path: "/signup", element: <SignupPage /> },
  // Mot de passe oublié : demande du lien, puis lien reçu par email (public).
  { path: "/forgot-password", element: <ForgotPasswordPage /> },
  { path: "/reset-password", element: <ResetPasswordPage /> },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <Layout />,
        children: [
          { path: "/", element: <DashboardPage /> },
          // Ventes & caisse (Sprint 2)
          { path: "/sales", element: <SalesPage /> },
          { path: "/sales/new", element: <NewSalePage /> },
          { path: "/sales/:id", element: <SaleDetailPage /> },
          { path: "/sales/:id/edit", element: <NewSalePage /> },
          { path: "/sale-returns", element: <SaleReturnsPage /> },
          { path: "/receivables", element: <ReceivablesPage /> },
          { path: "/cash", element: <CashPage /> },
          // Référentiels (Sprint 1)
          { path: "/products", element: <ProductsPage /> },
          { path: "/categories", element: <CategoriesPage /> },
          { path: "/places", element: <PlacesPage /> },
          { path: "/customers", element: <CustomersPage /> },
          { path: "/suppliers", element: <SuppliersPage /> },
          // Achats & fournisseurs (Sprint 4)
          { path: "/purchases", element: <PurchasesPage /> },
          { path: "/purchases/new", element: <NewPurchasePage /> },
          { path: "/purchases/:id", element: <PurchaseDetailPage /> },
          { path: "/payables", element: <PayablesPage /> },
          // Stock & inventaire (Sprint 5)
          { path: "/stock", element: <StockPage /> },
          { path: "/stock-counts", element: <StockCountsPage /> },
          { path: "/stock-counts/new", element: <NewStockCountPage /> },
          { path: "/stock-counts/:id", element: <StockCountDetailPage /> },
          { path: "/replenishments", element: <ReplenishmentsPage /> },
          { path: "/replenishments/new", element: <NewReplenishmentPage /> },
          { path: "/replenishments/:id", element: <ReplenishmentDetailPage /> },
          { path: "/transfers", element: <TransfersPage /> },
          { path: "/transfers/new", element: <NewTransferPage /> },
          { path: "/transfers/:id", element: <TransferDetailPage /> },
          { path: "/transfers/:id/edit", element: <NewTransferPage /> },
          // Dépenses, trésorerie & comptabilité (Sprint 6)
          { path: "/expenses", element: <ExpensesPage /> },
          { path: "/expense-categories", element: <ExpenseCategoriesPage /> },
          { path: "/treasury", element: <TreasuryPage /> },
          { path: "/accounting", element: <AccountingPage /> },
          // Tableau de bord, rapports & notifications (Sprint 7)
          { path: "/reports", element: <ReportsPage /> },
          { path: "/notifications", element: <NotificationsPage /> },
          // Administration & finitions (Sprint 8)
          { path: "/admin", element: <AdminPage /> },
          { path: "/password", element: <ChangePasswordPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
]);
