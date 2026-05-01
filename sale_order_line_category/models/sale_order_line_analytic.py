from odoo import models, api

class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _get_order_reference_value(self):
        self.ensure_one()
        for fname in ("Reference", "reference", "client_order_ref"):
            if fname in self._fields:
                return (getattr(self, fname) or "").strip()
        return ""

    def _ensure_and_sync_analytic_account(self):
        AnalyticAccount = self.env["account.analytic.account"]
        AnalyticPlan = self.env["account.analytic.plan"]

        for order in self:
            if not order.name or not order.company_id:
                continue

            analytic = AnalyticAccount.search([
                ("name", "=", order.name),
                ("company_id", "=", order.company_id.id),
            ], limit=1)

            reference_val = order._get_order_reference_value()
            customer_id = order.partner_id.id if order.partner_id else False

            # ✅ لو مش موجود: create
            if not analytic:
                plan = AnalyticPlan.search([], limit=1)
                if not plan:
                    continue
                analytic = AnalyticAccount.create({
                    "name": order.name,
                    "company_id": order.company_id.id,
                    "plan_id": plan.id,
                    "partner_id": customer_id,
                    "code": reference_val,
                })
            else:
                # ✅ لو موجود: update
                vals = {}
                if customer_id and analytic.partner_id.id != customer_id:
                    vals["partner_id"] = customer_id
                if reference_val and (analytic.code or "") != reference_val:
                    vals["code"] = reference_val
                if vals:
                    analytic.write(vals)

            # ✅ NEW: نزّل المشروع (Analytic) على سطور الـ SO
            # يكتب 100% على الحساب التحليلي لو السطر مفيهوش توزيع
            if analytic and order.order_line and "analytic_distribution" in order.order_line._fields:
                for line in order.order_line:
                    if line.analytic_distribution:
                        continue
                    line.analytic_distribution = {str(analytic.id): 100}

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._ensure_and_sync_analytic_account()
        return orders

    def write(self, vals):
        res = super().write(vals)
        self._ensure_and_sync_analytic_account()
        return res
