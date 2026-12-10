from django.urls import path
from rest_framework.routers import DefaultRouter

from . import business, extras, reports, users, views

router = DefaultRouter(trailing_slash=False)
# Référentiels (sprint 9)
router.register("product-types", views.ProductTypeViewSet, basename="product-type")
router.register("products", views.ProductViewSet, basename="product")
router.register("product-parameters", views.ProductParametersViewSet, basename="product-parameters")
router.register("storages", views.StorageViewSet, basename="storage")
router.register("stores", views.StoreViewSet, basename="store")
router.register("customers", views.CustomerViewSet, basename="customer")
router.register("suppliers", views.SupplierViewSet, basename="supplier")
router.register("cash-registers", views.CashRegisterViewSet, basename="cash-register")
router.register("coffres", views.CoffreViewSet, basename="coffre")
router.register("expense-categories", views.ExpenseCategoryViewSet, basename="expense-category")
# Documents & actions métier (sprint 10 / API 2)
router.register("sales", business.SaleViewSet, basename="sale")
router.register("sale-returns", business.SaleReturnViewSet, basename="sale-return")
router.register("purchases", business.PurchaseViewSet, basename="purchase")
router.register("cash-sessions", business.CashSessionViewSet, basename="cash-session")
router.register("stock-counts", business.StockCountViewSet, basename="stock-count")
router.register("replenishments", business.ReplenishmentViewSet, basename="replenishment")
router.register("transfers", business.TransferViewSet, basename="transfer")

urlpatterns = [
    path("company", views.company_detail, name="company"),
    path("settings", views.settings_list, name="settings"),
    path("settings/<str:key>", views.settings_update, name="settings-update"),
    # Utilisateurs, rôles, privilèges (RG-X6)
    path("privileges", users.privileges, name="privileges"),
    path("roles", users.roles, name="roles"),
    path("roles/<int:pk>", users.role_detail, name="role-detail"),
    path("users", users.users, name="users"),
    path("users/<int:pk>", users.user_detail, name="user-detail"),
    path("users/<int:pk>/invite", users.user_invite, name="user-invite"),
    path("users/<int:pk>/places", users.user_places, name="user-places"),
    path("users/<int:pk>/roles", users.user_roles, name="user-roles"),
    path("users/<int:pk>/roles/<int:role_id>", users.user_role_remove, name="user-role-remove"),
    # Stock
    path("stocks", business.stocks, name="stocks"),
    path("stock-movements", business.stock_movements, name="stock-movements"),
    path("stock-movements/adjustments", business.stock_adjustment, name="stock-adjustment"),
    path("stock-movements/opening", extras.stock_opening, name="stock-opening"),
    # Comptabilité
    path("gl-accounts", business.gl_accounts, name="gl-accounts"),
    path("gl-entries", business.gl_entries, name="gl-entries"),
    path("accounting-periods", business.accounting_periods, name="accounting-periods"),
    path("accounting-periods/<int:pk>/close", business.close_period, name="accounting-period-close"),
    path("accounting/trial-balance", business.trial_balance, name="trial-balance"),
    # Notifications
    path("notifications", business.notifications, name="notifications"),
    path("notifications/read-all", business.notifications_read_all, name="notifications-read-all"),
    path("notifications/<int:pk>/read", business.notification_read, name="notification-read"),
    # Rapports (§13.11)
    path("reports/dashboard", reports.dashboard, name="report-dashboard"),
    path("reports/sales", reports.sales, name="report-sales"),
    path("reports/margin", reports.margin, name="report-margin"),
    path("reports/stock", reports.stock, name="report-stock"),
    path("reports/cash", reports.cash, name="report-cash"),
    path("reports/receivables", reports.receivables, name="report-receivables"),
    path("reports/payables", reports.payables, name="report-payables"),
    path("reports/expenses", reports.expenses, name="report-expenses"),
    path("reports/<str:report>/export", reports.export, name="report-export"),
    # Dépenses, apports, remboursements (§13.7)
    path("expenses", extras.expenses, name="expenses"),
    path("expenses/<int:pk>/approve", extras.expense_approve, name="expense-approve"),
    path("capital-injections", extras.capital_injections, name="capital-injections"),
    path("credit-repayments", extras.credit_repayments, name="credit-repayments"),
    # Médias (§13.12)
    path("media/<str:entity>/<str:uuid>", extras.media, name="media"),
]
urlpatterns += router.urls
