# ملف models/product_category.py في موديولك الكاستم
from odoo import models, fields,api
from odoo.exceptions import ValidationError

class ProductCategory(models.Model):
    _inherit = "product.category"

    responsible_user_id = fields.Many2one(
        "res.users",
        string="الموظف المسؤول",
    )
    so_percentage_ids = fields.One2many(
        "product.category.so.percentage",
        "category_id",
        string="SO Percentages"
    )

    employee_percentage = fields.Float(string="Default Employee %", default=0.0)

    @api.depends("budget_cost", "product_id", "order_id")
    def _compute_budget_cost_result(self):
        for line in self:
            base = line.budget_cost or 0.0
            pct = 0.0  # ✅ default = 0%

            if line.product_id and line.product_id.categ_id and line.order_id:
                category = line.product_id.categ_id

                record = category.so_percentage_ids.filtered(
                    lambda r: r.sale_order_id.id == line.order_id.id
                )

                if record:
                    pct = (record[0].employee_percentage or 0.0) / 100.0
                else:
                    pct = 0.0

            line.budget_cost_result = base + (base * pct)
