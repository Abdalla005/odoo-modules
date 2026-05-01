from odoo import models

class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_draft(self):
        res = super().action_draft()

        Budget = self.env["budget.analytic"]

        for order in self:

            # ---------------------------
            # 🔓 1. Unlock Tasks
            # ---------------------------
            project = order.project_id
            if project:
                tasks = project.task_ids.filtered(lambda t: t.is_budget_locked)

                if tasks:
                    tasks.action_unlock_budget()

            # ---------------------------
            # 🔓 2. Reset Budget to Draft
            # ---------------------------
            budget = Budget.search([
                ("name", "=", order.name)
            ], limit=1)

            if budget and budget.state != "draft":
                if hasattr(budget, "action_budget_draft"):
                    budget.action_budget_draft()
                else:
                    budget.state = "draft"

        return res