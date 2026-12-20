from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.branches.models import Branch
from apps.inventory.models import Brand, Category, Product, StockMovement


class LiveProductIdentifierTests(TestCase):
    databases = {"default"}

    def setUp(self):
        self.branch = Branch.objects.using("default").create(
            branch_code="TEST-ID", branch_name="Test identifier branch", tax_mode="VAT"
        )
        self.other = Branch.objects.using("default").create(
            branch_code="TEST-ID2", branch_name="Other branch", tax_mode="NON_VAT"
        )
        self.brand = Brand.objects.using("default").create(name="Test identifier brand")
        self.category = Category.objects.using("default").create(name="Test identifier category")

    def make_product(self, **kwargs):
        values = dict(
            branch_id=self.branch.pk, brand_id=self.brand.pk,
            category_id=self.category.pk, product_name="Inventory test product",
            sku="SKU-REUSE", barcode="BAR-REUSE",
        )
        values.update(kwargs)
        return Product.objects.using("default").create(**values)

    def test_reuse_keeps_old_movement_and_blocks_restore(self):
        old = self.make_product()
        movement = StockMovement.objects.using("default").create(
            movement_number="REUSE-MOVE-1", product_id=old.pk, branch_id=self.branch.pk,
            movement_type="OPENING", quantity=0, previous_stock=0, new_stock=0,
        )
        old.is_deleted = True
        old.save(using="default", update_fields=["is_deleted"])
        new = self.make_product()
        self.assertNotEqual(old.pk, new.pk)
        movement.refresh_from_db(using="default")
        self.assertEqual(movement.product_id, old.pk)
        self.assertEqual(
            Product.objects.using("default").get(
                branch_id=self.branch.pk, barcode="BAR-REUSE", is_deleted=False
            ).pk, new.pk
        )
        with self.assertRaises(IntegrityError), transaction.atomic(using="default"):
            Product.objects.using("default").filter(pk=old.pk).update(is_deleted=False)

    def test_active_duplicates_rejected(self):
        self.make_product()
        with self.assertRaises(IntegrityError), transaction.atomic(using="default"):
            self.make_product(sku="sku-reuse", barcode="OTHER-BAR")
        with self.assertRaises(IntegrityError), transaction.atomic(using="default"):
            self.make_product(sku="OTHER-SKU")

    def test_other_branch_identifiers_are_independent(self):
        self.make_product()
        self.make_product(branch_id=self.other.pk)

    def test_inactive_but_not_deleted_product_still_reserves_identifiers(self):
        self.make_product(is_active=False)
        with self.assertRaises(IntegrityError), transaction.atomic(using="default"):
            self.make_product()
