from odoo import models, fields,_
from odoo.exceptions import ValidationError
class ProductCategorySOPercentage(models.Model):
    _name = "product.category.so.percentage"
    _description = "Employee Percentage per SO per Category"
    _rec_name = "sale_order_id"

    category_id = fields.Many2one(
        "product.category",
        string="Category",
        required=True,
        ondelete="cascade",
    )

    sale_order_id = fields.Many2one(
        "sale.order",
        string="Sale Order",
        required=True,
    )

    employee_percentage = fields.Float(
        string="نسبه %",
        default=0.0,
        required=True,
    )

    _sql_constraints = [
        (
            "uniq_category_so",
            "unique(category_id, sale_order_id)",
            "This SO already exists for this Category!"
        )
    ]

class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_add_percentage(self):
        """
        زر Add Percentage:
        - ياخد SO الحالي
        - يلف على كل Order Lines اللي فيها Product
        - يجيب Category من المنتج
        - يضيف SO في جدول النسب للكاتيجوري دي
        - لو النسبة مش موجودة يحط default = آخر نسبة موجودة في نفس الكاتيجوري
        """

        SoPercent = self.env["product.category.so.percentage"]

        for order in self:

            # ✅ نجيب كل السطور اللي فيها منتجات فقط (مش section / note)
            valid_lines = order.order_line.filtered(
                lambda l: not l.display_type and l.product_id
            )

            if not valid_lines:
                raise ValidationError(_("No valid product lines found."))

            for line in valid_lines:

                categ = line.product_id.categ_id
                if not categ:
                    continue

                # ✅ هل SO موجود قبل كده في الكاتيجوري دي؟
                existing = SoPercent.search([
                    ("category_id", "=", categ.id),
                    ("sale_order_id", "=", order.id),
                ], limit=1)

                if existing:
                    continue  # موجود قبل كده خلاص

                # ✅ آخر نسبة موجودة في نفس الكاتيجوري
                last_percent = SoPercent.search([
                    ("category_id", "=", categ.id)
                ], order="id desc", limit=1)

                default_percent = last_percent.employee_percentage if last_percent else 0.0

                # ✅ إنشاء سطر جديد
                SoPercent.create({
                    "category_id": categ.id,
                    "sale_order_id": order.id,
                    "employee_percentage": default_percent,
                })
            order.percentage_added = True
        return True
