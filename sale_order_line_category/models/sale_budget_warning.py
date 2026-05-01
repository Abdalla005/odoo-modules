from odoo import models, fields


class SaleBudgetWarning(models.TransientModel):
    _name = "sale.budget.warning"
    _description = "Sale Budget Warning"

    sale_order_id = fields.Many2one("sale.order")
    message = fields.Text(readonly=True)

    def action_confirm(self):
        return self.sale_order_id.with_context(
            skip_budget_check=True
        ).action_confirm()

