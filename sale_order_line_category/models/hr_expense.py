from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class HrExpense(models.Model):
    _inherit = "hr.expense"

    # =====================================================
    # FIELDS
    # =====================================================

    sale_product_id = fields.Many2one(
        "product.product",
        string="Project Product",
        required=True,
        domain="[('id', 'in', allowed_product_ids)]",

    )

    product_budget = fields.Float(
        string="Product Budget",
        compute="_compute_budget_fields",
        store=False,

    )

    remaining_budget = fields.Float(
        string="Remaining Budget",
        compute="_compute_budget_fields",
        store=False,
    )
    allowed_product_ids = fields.Many2many(
        "product.product",
        compute="_compute_allowed_products",
    )

    @api.depends("analytic_distribution")
    def _compute_allowed_products(self):
        for exp in self:

            exp.allowed_product_ids = False

            if not exp.analytic_distribution:
                continue

            analytic_ids = list(exp.analytic_distribution.keys())
            if not analytic_ids:
                continue

            analytic_id = int(analytic_ids[0])

            sale_lines = self.env["sale.order.line"].search([
                ("order_id.state", "in", ["draft", "sent", "sale", "done"]),
            ])

            sale_lines = sale_lines.filtered(
                lambda l: l.analytic_distribution
                          and str(analytic_id) in l.analytic_distribution
            )

            products = sale_lines.mapped("product_id")

            exp.allowed_product_ids = products

    # =====================================================
    # APPROVE CHECK (FINAL CONTROL)
    # =====================================================

    def action_approve_expense(self):

        for exp in self:

            if not exp.sale_product_id or not exp.analytic_distribution:
                continue

            analytic_ids = list(exp.analytic_distribution.keys())
            if not analytic_ids:
                continue

            analytic_id = int(analytic_ids[0])

            # -------- Budget --------
            sale_lines = self.env["sale.order.line"].search([
                ("order_id.state", "in", ["sale", "done"]),
                ("product_id", "=", exp.sale_product_id.id),
            ])

            sale_lines = sale_lines.filtered(
                lambda l: l.analytic_distribution
                          and str(analytic_id) in l.analytic_distribution
            )

            allowed = sum(sale_lines.mapped("budget_cost"))

            # -------- PO --------
            purchase_lines = self.env["purchase.order.line"].search([
                ("order_id.state", "in", ["purchase", "done"]),
                ("product_id", "=", exp.sale_product_id.id),
            ])

            purchase_lines = purchase_lines.filtered(
                lambda l: l.analytic_distribution
                          and str(analytic_id) in l.analytic_distribution
            )

            po_spent = sum(purchase_lines.mapped("price_subtotal"))

            # -------- Previous Expenses --------
            previous_expenses = self.search([
                ("id", "!=", exp.id),
                ("state", "in", ["approved", "done"]),
                ("sale_product_id", "=", exp.sale_product_id.id),
            ])

            previous_expenses = previous_expenses.filtered(
                lambda e: e.analytic_distribution
                          and str(analytic_id) in e.analytic_distribution
            )

            expense_spent = sum(previous_expenses.mapped("total_amount"))

            total_after = po_spent + expense_spent + exp.total_amount

            if total_after > allowed:

                has_group = self.env.user.has_group(
                    "sale_order_line_category.group_expense_budget_override"
                )

                # ❌ بدون صلاحية → منع مباشر
                if not has_group:
                    raise ValidationError(_(
                        "❌ Budget Exceeded!\n\n"
                        "Allowed: %.2f\n"
                        "Total After: %.2f"
                    ) % (allowed, total_after))

                # ✅ مع صلاحية → Wizard
                return {
                    "type": "ir.actions.act_window",
                    "res_model": "expense.budget.warning",
                    "view_mode": "form",
                    "target": "new",
                    "context": {
                        "default_expense_id": exp.id,
                        "default_message": (
                            f"⚠ Budget Exceeded!\n\n"
                            f"Allowed: {allowed}\n"
                            f"Total After: {total_after}\n\n"
                            f"Do you want to continue?"
                        ),
                    },
                }

        return super().action_approve_expense()

    # =====================================================
    # SUBMIT CHECK (نفس الحماية هنا)
    # =====================================================

    def action_submit_expenses(self):

        if not self.env.context.get("skip_budget_check"):

            for exp in self:

                if not exp.sale_product_id or not exp.analytic_distribution:
                    continue

                analytic_ids = list(exp.analytic_distribution.keys())
                if not analytic_ids:
                    continue

                analytic_id = int(analytic_ids[0])

                sale_lines = self.env["sale.order.line"].search([
                    ("order_id.state", "in", ["sale", "done"]),
                    ("product_id", "=", exp.sale_product_id.id),
                ])

                sale_lines = sale_lines.filtered(
                    lambda l: l.analytic_distribution
                              and str(analytic_id) in l.analytic_distribution
                )

                allowed = sum(sale_lines.mapped("budget_cost"))

                purchase_lines = self.env["purchase.order.line"].search([
                    ("order_id.state", "in", ["purchase", "done"]),
                    ("product_id", "=", exp.sale_product_id.id),
                ])

                purchase_lines = purchase_lines.filtered(
                    lambda l: l.analytic_distribution
                              and str(analytic_id) in l.analytic_distribution
                )

                po_spent = sum(purchase_lines.mapped("price_subtotal"))

                previous_expenses = self.search([
                    ("id", "!=", exp.id),
                    ("state", "in", ["submit", "approved", "done"]),
                    ("sale_product_id", "=", exp.sale_product_id.id),
                ])

                previous_expenses = previous_expenses.filtered(
                    lambda e: e.analytic_distribution
                              and str(analytic_id) in e.analytic_distribution
                )

                expense_spent = sum(previous_expenses.mapped("total_amount"))

                total_after = po_spent + expense_spent + exp.total_amount

                if total_after > allowed:

                    has_group = self.env.user.has_group(
                        "sale_order_line_category.group_expense_budget_override"
                    )

                    if not has_group:
                        raise ValidationError(_(
                            "❌ Budget Exceeded!\n\n"
                            "Allowed: %.2f\n"
                            "Total After: %.2f"
                        ) % (allowed, total_after))

                    return {
                        "type": "ir.actions.act_window",
                        "res_model": "expense.budget.warning",
                        "view_mode": "form",
                        "target": "new",
                        "context": {
                            "default_expense_id": exp.id,
                            "default_message": (
                                f"⚠ Budget Exceeded!\n\n"
                                f"Allowed: {allowed}\n"
                                f"Total After: {total_after}\n\n"
                                f"Do you want to continue?"
                            ),
                        },
                    }

        return super().action_submit_expenses()

    # =====================================================
    # COMPUTE
    # =====================================================

    @api.depends("sale_product_id", "analytic_distribution", "total_amount")
    def _compute_budget_fields(self):

        for exp in self:

            exp.product_budget = 0.0
            exp.remaining_budget = 0.0

            if not exp.sale_product_id or not exp.analytic_distribution:
                continue

            analytic_ids = list(exp.analytic_distribution.keys())
            if not analytic_ids:
                continue

            analytic_id = int(analytic_ids[0])

            sale_lines = self.env["sale.order.line"].search([
                ("order_id.state", "in", ["sale", "done"]),
                ("product_id", "=", exp.sale_product_id.id),
            ])

            sale_lines = sale_lines.filtered(
                lambda l: l.analytic_distribution
                          and str(analytic_id) in l.analytic_distribution
            )

            allowed_budget = sum(sale_lines.mapped("budget_cost"))

            purchase_lines = self.env["purchase.order.line"].search([
                ("order_id.state", "in", ["purchase", "done"]),
                ("product_id", "=", exp.sale_product_id.id),
            ])

            purchase_lines = purchase_lines.filtered(
                lambda l: l.analytic_distribution
                          and str(analytic_id) in l.analytic_distribution
            )

            po_spent = sum(purchase_lines.mapped("price_subtotal"))

            previous_expenses = self.search([
                ("id", "!=", exp.id),
                ("state", "in", ["submit", "approved", "done"]),
                ("sale_product_id", "=", exp.sale_product_id.id),
            ])

            previous_expenses = previous_expenses.filtered(
                lambda e: e.analytic_distribution
                          and str(analytic_id) in e.analytic_distribution
            )

            expense_spent = sum(previous_expenses.mapped("total_amount"))

            total_spent = po_spent + expense_spent

            exp.product_budget = allowed_budget
            exp.remaining_budget = (
                    allowed_budget - total_spent - (exp.total_amount or 0.0)
            )


class ExpenseBudgetWarning(models.TransientModel):
    _name = "expense.budget.warning"
    _description = "Expense Budget Warning"

    expense_id = fields.Many2one("hr.expense")
    message = fields.Text(readonly=True)

    def action_confirm(self):
        return self.expense_id.with_context(
            skip_budget_check=True
        ).action_submit_expenses()