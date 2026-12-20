from django.db import transaction
from django.db.models.deletion import ProtectedError, RestrictedError
from django.test import TestCase

from apps.branch_data.models import MasterInventorySyncLog
from apps.branches.models import Branch
from apps.inventory.models import (
    Brand, Category, Product, ProductVariant, ProductStock,
    Rack, RackStockAllocation, StockMovement, StockAdjustment,
)
from apps.purchases.models import PurchaseOrder, PurchaseOrderItem
from apps.suppliers.models import Supplier


class ProductOwnedCascadeTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.branch = Branch.objects.using("default").create(
            branch_code="CASCADE-TEST", branch_name="Cascade test", tax_mode="VAT",
        )
        self.brand = Brand.objects.using("default").create(name="Cascade brand")
        self.category = Category.objects.using("default").create(name="Cascade category")
        self.product = Product.objects.using("default").create(
            branch_id=self.branch.pk, brand_id=self.brand.pk,
            category_id=self.category.pk, product_name="Delete me",
            sku="CASCADE-SKU", barcode="CASCADE-BAR", has_variants=True,
            is_deleted=True,
        )
        self.variant = ProductVariant.objects.using("default").create(
            product_id=self.product.pk, attributes={"color": "black"},
        )
        self.stock = ProductStock.objects.using("default").create(
            product_id=self.product.pk, variant_id=self.variant.pk,
            branch_id=self.branch.pk, current_stock=4,
        )
        self.rack = Rack.objects.using("default").create(
            branch_id=self.branch.pk, rack_code="CASCADE-RACK",
        )
        self.allocation = RackStockAllocation.objects.using("default").create(
            stock_id=self.stock.pk, rack_id=self.rack.pk, quantity=4,
        )
        self.movement = StockMovement.objects.using("default").create(
            movement_number="CASCADE-MOVE", product_id=self.product.pk,
            variant_id=self.variant.pk, branch_id=self.branch.pk,
            movement_type="OPENING", quantity=4, previous_stock=0, new_stock=4,
        )
        self.adjustment = StockAdjustment.objects.using("default").create(
            adjustment_number="CASCADE-ADJ", product_id=self.product.pk,
            variant_id=self.variant.pk, branch_id=self.branch.pk,
            adjustment_type="ADD", quantity=1, reason="Test",
        )
        self.sync = MasterInventorySyncLog.objects.using("default").create(
            source_branch_id=self.branch.pk, master_branch_id=self.branch.pk,
            product_id=self.product.pk, variant_id=self.variant.pk,
            source_database="default", movement_type="OPENING", quantity=4,
        )

    def owned_rows(self):
        return (
            (Product, self.product.pk), (ProductVariant, self.variant.pk),
            (ProductStock, self.stock.pk), (RackStockAllocation, self.allocation.pk),
            (StockMovement, self.movement.pk), (StockAdjustment, self.adjustment.pk),
            (MasterInventorySyncLog, self.sync.pk),
        )

    def test_product_delete_cascades_stock_and_history_even_when_stock_nonzero(self):
        targets = self.owned_rows()
        self.product.delete(using="default")
        for model, pk in targets:
            self.assertFalse(model.objects.using("default").filter(pk=pk).exists(), model.__name__)
        for model, pk in [(Brand, self.brand.pk), (Category, self.category.pk), (Rack, self.rack.pk), (Branch, self.branch.pk)]:
            self.assertTrue(model.objects.using("default").filter(pk=pk).exists())
        replacement = Product.objects.using("default").create(
            branch_id=self.branch.pk, brand_id=self.brand.pk, category_id=self.category.pk,
            product_name="Replacement", sku="CASCADE-SKU", barcode="CASCADE-BAR",
        )
        self.assertTrue(replacement.pk)

    def test_variant_only_delete_still_protects_history(self):
        with self.assertRaises(RestrictedError), transaction.atomic(using="default"):
            self.variant.delete(using="default")
        for model, pk in self.owned_rows():
            self.assertTrue(model.objects.using("default").filter(pk=pk).exists())

    def test_purchase_reference_blocks_cascade_without_partial_deletion(self):
        supplier = Supplier.objects.using("default").create(
            supplier_name="Cascade supplier", supplier_code="CASCADE-SUP",
            branch_id=self.branch.pk,
        )
        po = PurchaseOrder.objects.using("default").create(
            po_number="CASCADE-PO", branch_id=self.branch.pk, supplier_id=supplier.pk,
        )
        item = PurchaseOrderItem.objects.using("default").create(
            purchase_order_id=po.pk, product_id=self.product.pk, variant_id=self.variant.pk,
            quantity=1, unit_price=10, line_total=10,
        )
        with self.assertRaises(ProtectedError), transaction.atomic(using="default"):
            self.product.delete(using="default")
        for model, pk in self.owned_rows():
            self.assertTrue(model.objects.using("default").filter(pk=pk).exists(), model.__name__)
        self.assertTrue(PurchaseOrderItem.objects.using("default").filter(pk=item.pk).exists())
