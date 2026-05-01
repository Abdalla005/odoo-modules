from odoo import models, fields, api


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    remaining_budget = fields.Float(
        string="Remaining Budget",
        compute="_compute_remaining_budget_custom",
        store=False,
    )

    product_budget = fields.Float(
        string="Product Budget",
        compute="_compute_remaining_budget_custom",
        store=False,
    )

    # =====================================================
    # COMPUTE
    # =====================================================
    @api.depends("product_id", "analytic_distribution", "price_subtotal")
    def _compute_remaining_budget(self):

        for line in self:
            line.remaining_budget = 0.0

            if not line.product_id or not line.analytic_distribution:
                continue

            analytic_ids = list(line.analytic_distribution.keys())
            if not analytic_ids:
                continue

            analytic_id = int(analytic_ids[0])

            # =========================
            # 1️⃣ Allowed Budget
            # =========================
            sale_lines = self.env["sale.order.line"].search([
                ("order_id.state", "in", ["sale", "done"]),
                ("product_id", "=", line.product_id.id),
            ])

            sale_lines = sale_lines.filtered(
                lambda l: l.analytic_distribution
                          and str(analytic_id) in l.analytic_distribution
            )

            allowed = sum(sale_lines.mapped("budget_cost"))

            # =========================
            # 2️⃣ PO Spent
            # =========================
            purchase_lines = self.env["purchase.order.line"].search([
                ("order_id.state", "in", ["purchase", "done"]),
                ("product_id", "=", line.product_id.id),
            ])

            purchase_lines = purchase_lines.filtered(
                lambda l: l.analytic_distribution
                          and str(analytic_id) in l.analytic_distribution
            )

            po_spent = sum(purchase_lines.mapped("price_subtotal"))

            # =========================
            # 3️⃣ Expense Spent
            # =========================
            expenses = self.env["hr.expense"].search([
                ("state", "in", ["submit", "approved", "done"]),
                ("sale_product_id", "=", line.product_id.id),
            ])

            expenses = expenses.filtered(
                lambda e: e.analytic_distribution
                          and str(analytic_id) in e.analytic_distribution
            )

            expense_spent = sum(expenses.mapped("total_amount"))

            # =========================
            # 4️⃣ Remaining
            # =========================
            line.remaining_budget = allowed - po_spent - expense_spent