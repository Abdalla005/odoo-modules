from odoo import models, _
from odoo.exceptions import ValidationError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def _get_po_amount_per_analytic_product(self):
        """ {(analytic_id, product_id): amount} """
        totals = {}
        for line in self.order_line:
            product = line.product_id
            if not product:
                continue

            aa = getattr(line, "account_analytic_id", False)
            if not aa and getattr(line, "analytic_distribution", False):
                analytic_ids = list(line.analytic_distribution.keys())
                if analytic_ids:
                    aa = self.env["account.analytic.account"].browse(int(analytic_ids[0]))

            if not aa:
                continue

            key = (aa.id, product.id)
            totals[key] = totals.get(key, 0.0) + line.price_subtotal
        return totals

    def _get_existing_po_amount_per_analytic_product(self, analytic_id, product_id, current_order_id):
        confirmed_orders = self.env["purchase.order"].search([
            ("state", "in", ["purchase", "done"]),
            ("id", "!=", current_order_id),
        ])

        total = 0.0
        for po in confirmed_orders:
            for l in po.order_line:
                if not l.product_id or l.product_id.id != product_id:
                    continue

                aa = getattr(l, "account_analytic_id", False)
                if not aa and getattr(l, "analytic_distribution", False):
                    analytic_ids = list(l.analytic_distribution.keys())
                    if analytic_ids:
                        aa = self.env["account.analytic.account"].browse(int(analytic_ids[0]))

                if not aa or aa.id != analytic_id:
                    continue

                total += l.price_subtotal
        return total

    def _check_product_budget(self):
        BudgetProjectLine = self.env["budget.project.line"]
        BudgetAnalytic = self.env["budget.analytic"]
        HrExpense = self.env["hr.expense"]

        for order in self:
            totals = order._get_po_amount_per_analytic_product()
            if not totals:
                continue

            for (analytic_id, product_id), current_po_amount in totals.items():

                budgets = BudgetAnalytic.search([
                    ("budget_line_ids.account_id", "=", analytic_id),
                ])

                if not budgets:
                    continue

                budget_lines = BudgetProjectLine.search([
                    ("product_ids", "=", product_id),
                    ("budget_analytic_id", "in", budgets.ids),
                ])

                if not budget_lines:
                    product = self.env["product.product"].browse(product_id)
                    analytic = self.env["account.analytic.account"].browse(analytic_id)
                    raise ValidationError(_(
                        "Product '%(product)s' is not budgeted for project '%(project)s'.\n"
                        "Please add it to the project's budget before confirming this PO."
                    ) % {
                        "product": product.display_name,
                        "project": analytic.name,
                    })

                allowed_budget = sum(budget_lines.mapped("budget_cost")) or 0.0

                # -----------------------------
                # 1️⃣ Existing Purchase Orders
                # -----------------------------
                existing_po_amount = order._get_existing_po_amount_per_analytic_product(
                    analytic_id, product_id, order.id
                )

                # -----------------------------
                # 2️⃣ 🔥 Expenses (الجديد)
                # -----------------------------
                expense_total = 0.0

                expenses = HrExpense.search([
                    ("sale_product_id", "=", product_id),
                    ("state", "in", ["approved", "done"]),
                ])

                for exp in expenses:
                    dist = getattr(exp, "analytic_distribution", False) or {}
                    for key in dist.keys():
                        try:
                            key_id = int(key)
                        except:
                            key_id = 0

                        if key_id == analytic_id:
                            expense_total += exp.total_amount
                            break

                # -----------------------------
                # 3️⃣ Final Total
                # -----------------------------
                total_after = existing_po_amount + expense_total + current_po_amount

                if total_after > allowed_budget + 0.0001:

                    if self.env.user.has_group(
                        "sale_order_line_category.group_budget_override_purchase"
                    ) and not self._context.get("budget_override"):
                        return {
                            "type": "ir.actions.act_window",
                            "res_model": "purchase.budget.override.wizard",
                            "view_mode": "form",
                            "target": "new",
                            "context": {
                                "default_purchase_id": order.id,
                                "default_message": _(
                                    "Budget exceeded for product '%(product)s' in project '%(project)s'.\n\n"
                                    "Allowed: %(allowed).2f\n"
                                    "Already committed (POs): %(existing).2f\n"
                                    "Expenses: %(expenses).2f\n"
                                    "This Purchase Order: %(current).2f\n"
                                    "Total after this PO: %(total).2f\n\n"
                                    "Do you want to confirm anyway?"
                                ) % {
                                    "product": self.env["product.product"].browse(product_id).display_name,
                                    "project": self.env["account.analytic.account"].browse(analytic_id).name,
                                    "allowed": allowed_budget,
                                    "existing": existing_po_amount,
                                    "expenses": expense_total,
                                    "current": current_po_amount,
                                    "total": total_after,
                                }
                            }
                        }

                    raise ValidationError(_(
                        "Budget exceeded.\n\n"
                        "Allowed: %(allowed).2f\n"
                        "Already committed (POs): %(existing).2f\n"
                        "Expenses: %(expenses).2f\n"
                        "Total after this PO: %(total).2f"
                    ) % {
                        "allowed": allowed_budget,
                        "existing": existing_po_amount,
                        "expenses": expense_total,
                        "total": total_after,
                    })

    def button_confirm(self):
        if self._context.get("budget_override"):
            return super(PurchaseOrder, self).button_confirm()

        result = self._check_product_budget()

        if isinstance(result, dict):
            return result

        return super(PurchaseOrder, self).button_confirm()