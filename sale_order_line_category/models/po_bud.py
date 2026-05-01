from odoo import models, fields, api


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    budget_cost = fields.Float(
        string="Budget Cost",
        compute="_compute_budget_values",
        store=False,
    )
    remaining_budget = fields.Float(
        string="Remaining Budget",
        compute="_compute_budget_values",
        store=False,
    )

    @api.depends(
        "product_id",
        "analytic_distribution",
        "product_qty",
        "price_unit",
        "discount",
        "taxes_id",
        "currency_id",
        "order_id.state",  # ✅ مهم
    )
    def _compute_budget_values(self):
        """
        يحسب Budget Cost + Remaining Budget كل مرة تتغير فيها
        analytic_distribution أو product_id
        """
        BudgetProjectLine = self.env["budget.project.line"]
        Analytic = self.env["account.analytic.account"]

        for line in self:
            line.budget_cost = 0.0
            line.remaining_budget = 0.0

            if not line.product_id or not line.analytic_distribution:
                continue

            # الحصول على أول analytic ID
            try:
                analytic_ids = [int(k) for k in line.analytic_distribution.keys()]
            except Exception:
                analytic_ids = []

            analytic = Analytic.browse(analytic_ids[:1])

            if not analytic:
                continue

            # البحث عن budget.project.line الصحيح
            bpl = BudgetProjectLine.search([
                ("budget_analytic_id.budget_line_ids.account_id", "=", analytic.id),
                ("product_ids", "=", line.product_id.id),
            ], limit=1)

            if bpl:
                # تحديث إجباري لقيم remaining / purchased
                bpl._compute_purchase_and_remaining()

                line.budget_cost = bpl.budget_cost

                # خصم قيمة السطر الحالي فقط بعد التأكيد
                line.remaining_budget = bpl.remaining_budget

    @api.onchange(
        "product_id",
        "analytic_distribution",
        "product_qty",
        "price_unit",
        "discount",
        "taxes_id",
        "order_id",  # أو order_id.state مش دايمًا يشتغل في onchange
    )
    def _onchange_refresh_budget(self):
        """حتى يعيد الحساب live في الفورم"""
        self._compute_budget_values()
