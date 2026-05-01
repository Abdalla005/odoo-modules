from odoo import models, fields, api


class BudgetProjectLine(models.Model):
    _name = "budget.project.line"
    _description = "Budget Project Line"

    budget_analytic_id = fields.Many2one(
        "budget.analytic",
        string="Budget",
        ondelete="cascade",
    )

    task_id = fields.Many2one(
        "project.task",
        string="Task / Category",
    )

    product_ids = fields.Many2one(
        "product.product",
        string="Products",
    )

    budget_cost = fields.Float(
        string="Budget Cost",
        compute="_compute_budget_cost",
        inverse="_inverse_budget_cost",
        store=True,
    )

    purchased_amount = fields.Float(
        string="Purchased Amount",
        compute="_compute_purchase_and_remaining",
        store=True,
    )

    remaining_budget = fields.Float(
        string="Remaining Budget",
        compute="_compute_purchase_and_remaining",
        store=True,
    )
    expected_sale = fields.Float(
        string="Expected Sale",
        compute="_compute_sales_values",
        store=True
    )
    actual_sale = fields.Float(
        string="Actual Sale",
        compute="_compute_sales_values",
        store=True
    )
    actual_margin = fields.Float(
        string="Actual Margin",
        compute="_compute_margins",
        store=True,
    )

    budget_margin = fields.Float(
        string="Budget Margin",
        compute="_compute_margins",
        store=True,
    )

    @api.depends(
        "actual_sale",
        "purchased_amount",
        "expected_sale",
        "budget_cost",
    )
    def _compute_margins(self):
        for line in self:
            line.actual_margin = (line.actual_sale or 0.0) - (line.purchased_amount or 0.0)
            line.budget_margin = (line.expected_sale or 0.0) - (line.budget_cost or 0.0)

    @api.depends("product_ids", "task_id.sale_order_line_ids")
    def _compute_sales_values(self):
        for line in self:
            expected = 0
            actual = 0

            if line.task_id and line.product_ids:
                sol = line.task_id.sale_order_line_ids.filtered(
                    lambda l: l.product_id == line.product_ids
                )

                for s in sol:
                    expected += s.budget_cost_result
                    actual += s.price_subtotal

            line.expected_sale = expected
            line.actual_sale = actual

    # -------------------------- Budget Cost -------------------------- #
    @api.depends("product_ids", "task_id.sale_order_line_ids.budget_cost")
    def _compute_budget_cost(self):
        for line in self:
            cost = 0.0
            if line.task_id and line.product_ids:
                sol = line.task_id.sale_order_line_ids.filtered(
                    lambda l: l.product_id == line.product_ids
                )
                if sol:
                    cost = sol[0].budget_cost
            line.budget_cost = cost

    def _inverse_budget_cost(self):
        for line in self:
            if not (line.task_id and line.product_ids):
                continue
            sol = line.task_id.sale_order_line_ids.filtered(
                lambda l: l.product_id == line.product_ids
            )
            if sol:
                sol.write({"budget_cost": line.budget_cost})

    @api.depends(
        "budget_cost",
        "product_ids",
        "budget_analytic_id",
        "budget_analytic_id.budget_line_ids.account_id",
        "budget_analytic_id.date_from",
        "budget_analytic_id.date_to",
    )
    def _compute_purchase_and_remaining(self):

        PurchaseLine = self.env["purchase.order.line"]
        HrExpense = self.env["hr.expense"]

        for line in self:
            total = 0.0
            product = line.product_ids
            budget = line.budget_analytic_id

            analytic_accounts = budget.budget_line_ids.mapped("account_id")
            analytic_ids = set(analytic_accounts.ids)

            if product and budget and analytic_ids:

                # -----------------------------
                # 1️⃣ PURCHASES (زي ما هي)
                # -----------------------------
                domain = [
                    ("product_id", "=", product.id),
                    ("state", "in", ["purchase", "done"]),
                ]

                date_from = getattr(budget, "date_from", False)
                date_to = getattr(budget, "date_to", False)
                if date_from:
                    domain.append(("order_id.date_order", ">=", date_from))
                if date_to:
                    domain.append(("order_id.date_order", "<=", date_to))

                po_lines = PurchaseLine.search(domain)

                for pl in po_lines:
                    share = 0.0

                    aa = (
                            getattr(pl, "analytic_account_id", False)
                            or getattr(pl, "account_analytic_id", False)
                    )
                    if aa and aa.id in analytic_ids:
                        share = 1.0

                    if not share:
                        dist = getattr(pl, "analytic_distribution", False) or {}
                        for key, val in dist.items():
                            try:
                                key_id = int(key)
                            except:
                                digits = "".join(ch for ch in str(key) if ch.isdigit())
                                key_id = int(digits) if digits else 0

                            if key_id in analytic_ids:
                                share = val / 100.0 if val > 1 else float(val)
                                break

                    if share:
                        total += pl.price_unit * pl.product_qty * share

                # -----------------------------
                # 2️⃣ EXPENSES 🔥 الجديد
                # -----------------------------
                expense_domain = [
                    ("sale_product_id", "=", product.id),
                    ("state", "in", ["approved", "done"]),
                ]

                if date_from:
                    expense_domain.append(("date", ">=", date_from))
                if date_to:
                    expense_domain.append(("date", "<=", date_to))

                expenses = HrExpense.search(expense_domain)

                for exp in expenses:
                    share = 0.0
                    dist = getattr(exp, "analytic_distribution", False) or {}

                    for key, val in dist.items():
                        try:
                            key_id = int(key)
                        except:
                            digits = "".join(ch for ch in str(key) if ch.isdigit())
                            key_id = int(digits) if digits else 0

                        if key_id in analytic_ids:
                            share = val / 100.0 if val > 1 else float(val)
                            break

                    if share:
                        total += exp.total_amount * share

            line.purchased_amount = total
            line.remaining_budget = line.budget_cost - total