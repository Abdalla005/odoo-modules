from odoo import models, _
from odoo.exceptions import ValidationError


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        report = self._get_report_from_name(report_ref)

        if report.model == "sale.order" and res_ids:
            orders = self.env["sale.order"].browse(res_ids)

            for order in orders:

                bad_lines = order.order_line.filtered(
                    lambda l: not l.display_type and
                    (l.price_subtotal or 0.0) < (l.budget_cost_result or 0.0)
                )

                if bad_lines:

                    # 🔹 تحقق من الجروب
                    has_group = self.env.user.has_group(
                        "sale_order_line_category.group_sale_price_override"
                    )

                    details = "\n".join(
                        "- %s: Unit Price=%.2f < Min S Price=%.2f" % (
                            l.product_id.display_name,
                            l.price_unit or 0.0,
                            l.budget_cost_result or 0.0
                        )
                        for l in bad_lines
                    )

                    # ❌ مستخدم عادي
                    if not has_group:
                        raise ValidationError(_(
                            "لا يمكن طباعة العرض لأن Unit Price أقل من Min S Price:\n%s"
                        ) % details)

                    # ✅ المستخدم لديه صلاحية → يسمح بالطباعة
                    # لا نفعل شيء

        return super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)