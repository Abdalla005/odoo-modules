from odoo import models, fields, api


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    purchased_qty = fields.Float(
        string="Purchased Qty",
        compute="_compute_purchased_from_all",
        store=True,
    )

    purchased_amount = fields.Float(
        string="Purchased Amount",
        compute="_compute_purchased_from_all",
        store=True,
    )

    @api.depends("product_id", "analytic_distribution")
    def _compute_purchased_from_all(self):
        POL = self.env["purchase.order.line"]
        EXP = self.env["hr.expense"]

        for line in self:
            total_qty = 0.0
            total_amount = 0.0

            if not line.product_id or not line.analytic_distribution:
                line.purchased_qty = 0.0
                line.purchased_amount = 0.0
                continue

            try:
                analytic_ids = [int(k) for k in line.analytic_distribution.keys()]
            except Exception:
                analytic_ids = []

            if not analytic_ids:
                line.purchased_qty = 0.0
                line.purchased_amount = 0.0
                continue

            # =====================
            # PURCHASE
            # =====================
            pols = POL.search([
                ("product_id", "=", line.product_id.id),
                ("order_id.state", "in", ["purchase", "done"]),
            ])

            for pol in pols:
                if not pol.analytic_distribution:
                    continue

                if set(analytic_ids) & set(map(int, pol.analytic_distribution.keys())):
                    total_qty += pol.product_qty
                    total_amount += pol.price_subtotal

            # =====================
            # EXPENSE
            # =====================
            expenses = EXP.search([
                ("state", "in", ["approved", "done"]),
                ("sale_product_id", "=", line.product_id.id),
            ])

            for exp in expenses:
                if not exp.analytic_distribution:
                    continue

                if set(analytic_ids) & set(map(int, exp.analytic_distribution.keys())):
                    total_qty += 1
                    total_amount += exp.total_amount

            line.purchased_qty = total_qty
            line.purchased_amount = total_amount


# =========================
# EXPENSE LINE TRIGGER
# =========================
class HrExpense(models.Model):
    _inherit = "hr.expense"

    def action_approve_expense(self):
        res = super().action_approve_expense()
        self._update_sale_lines()
        return res

    def _update_sale_lines(self):
        SaleLine = self.env["sale.order.line"]

        for exp in self:
            if not exp.sale_product_id or not exp.analytic_distribution:
                continue

            lines = SaleLine.search([
                ("product_id", "=", exp.sale_product_id.id),
            ])

            # 🔥 الحل الصح
            lines.invalidate_recordset()
            lines._compute_purchased_from_all()


# =========================
# EXPENSE SHEET TRIGGER
# =========================
class HrExpenseSheet(models.Model):
    _inherit = "hr.expense.sheet"

    def action_approve_expense_sheets(self):
        res = super().action_approve_expense_sheets()

        SaleLine = self.env["sale.order.line"]

        for sheet in self:
            for exp in sheet.expense_line_ids:

                if not exp.sale_product_id or not exp.analytic_distribution:
                    continue

                lines = SaleLine.search([
                    ("product_id", "=", exp.sale_product_id.id),
                ])

                lines.invalidate_recordset()
                lines._compute_purchased_from_all()

        return res


# =========================
# PURCHASE TRIGGER
# =========================
class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def button_confirm(self):
        res = super().button_confirm()

        SaleLine = self.env["sale.order.line"]

        for order in self:
            for line in order.order_line:

                if not line.product_id or not line.analytic_distribution:
                    continue

                sol = SaleLine.search([
                    ("product_id", "=", line.product_id.id),
                ])

                sol.invalidate_recordset()
                sol._compute_purchased_from_all()

        return res
class ExpenseApproveDuplicate(models.TransientModel):
    _inherit = "hr.expense.approve.duplicate"

    def action_approve(self):
        res = super().action_approve()

        SaleLine = self.env["sale.order.line"]

        for wizard in self:
            sheets = self.env["hr.expense.sheet"].browse(
                self.env.context.get("active_ids", [])
            )

            for sheet in sheets:
                for exp in sheet.expense_line_ids:

                    if not exp.sale_product_id or not exp.analytic_distribution:
                        continue

                    lines = SaleLine.search([
                        ("product_id", "=", exp.sale_product_id.id),
                    ])

                    # 🔥 هنا بقى بعد approve الحقيقي
                    lines.invalidate_recordset()
                    lines._compute_purchased_from_all()

        return res