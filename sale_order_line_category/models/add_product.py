# ملف جديد مثلاً: models/budget_line_quantity.py

from odoo import models, fields, api

class BudgetLine(models.Model):
    _inherit = "budget.line"

    # الكمية اللي جاية من الـ Sales
    so_quantity = fields.Float(
        string="Quantity",
        compute="_compute_so_quantity",
        store=True,
    )

    @api.depends('budget_analytic_id')
    def _compute_so_quantity(self):
        SaleOrderLine = self.env['sale.order.line']
        for line in self:
            qty = 0.0

            if not line.budget_analytic_id:
                line.so_quantity = 0.0
                continue

            # هنا حط الـ domain اللي يناسب ربطك بين الـ Budget و الـ Sale Order Line
            sol_lines = SaleOrderLine.search([
                # مثال بسيط: كل السطور في نفس الشركة
                ('company_id', '=', line.company_id.id),
            ])

            for sol in sol_lines:
                qty += sol.product_uom_qty

            line.so_quantity = qty
