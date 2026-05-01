from odoo import models


class BudgetAnalytic(models.Model):
    _inherit = "budget.analytic"

    def action_view_budget_products(self):
        self.ensure_one()

        # إعادة حساب لكل سطور البادجت الحالي
        lines = self.env["budget.project.line"].search([
            ("budget_analytic_id", "=", self.id),
        ])
        lines.invalidate_model(["purchased_amount", "remaining_budget"])
        lines._compute_purchase_and_remaining()

        action = self.env.ref(
            "sale_order_line_category.action_budget_project_line_pivot"
        ).read()[0]

        action["view_mode"] = "pivot,list,form"
        action["domain"] = [("budget_analytic_id", "=", self.id)]

        ctx = dict(self._context or {})
        ctx.setdefault("default_budget_analytic_id", self.id)
        action["context"] = ctx

        return action
