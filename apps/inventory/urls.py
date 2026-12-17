from django.urls import path
from .stock_aging_api import stock_aging_report
from .barcode_scanner import barcode_scan
from rest_framework.routers import DefaultRouter

from .views import (
    BrandViewSet,
    CategoryViewSet,
    ProductViewSet,
    RackViewSet,
    RackAllocationViewSet,
    StockAdjustmentViewSet,
    StockMovementViewSet,
    StockViewSet,
    low_stock_products,
)

router = DefaultRouter()
router.register("products", ProductViewSet, basename="product")
router.register("brands", BrandViewSet, basename="brand")
router.register("categories", CategoryViewSet, basename="category")
router.register("racks", RackViewSet, basename="rack")
router.register("rack-allocations", RackAllocationViewSet, basename="rack-allocation")
router.register("inventory/stock", StockViewSet, basename="stock")
router.register("inventory/movements", StockMovementViewSet, basename="movement")
router.register("inventory/adjustments", StockAdjustmentViewSet, basename="adjustment")

urlpatterns = [
    path("inventory/barcode-scanner/", barcode_scan, name="inventory-barcode-scanner"),
    path("inventory/low-stock/", low_stock_products, name="inventory-low-stock"),
    path("inventory/stock-aging/", stock_aging_report, name="inventory-stock-aging")
]
urlpatterns += router.urls
