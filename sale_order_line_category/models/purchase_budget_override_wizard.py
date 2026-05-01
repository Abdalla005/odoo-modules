from odoo import models, fields

class PurchaseBudgetOverrideWizard(models.TransientModel):
    _name = "purchase.budget.override.wizard"
    _description = "Budget Override Confirmation"

    purchase_id = fields.Many2one("purchase.order", required=True)
    message = fields.Text(readonly=True)

    def action_confirm_override(self):
        return self.purchase_id.with_context(
            budget_override=True,
            validate_analytic=True
        ).button_confirm()

