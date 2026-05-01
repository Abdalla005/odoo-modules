from odoo import models, fields


class SaleReport(models.Model):
    _inherit = "sale.report"

    # =========================
    # FIELDS
    # =========================
    project_date_start = fields.Date()
    project_date_end = fields.Date()
    commitment_date = fields.Datetime()

    purchased_qty = fields.Float(string="Purchased Qty")
    purchased_amount = fields.Float(string="Purchased Amount")

    # نفس الـ amount (من غير ضرب)
    purchased_total = fields.Float(string="Purchased Total")

    invoice_status_custom = fields.Selection(
        [
            ('draft', 'Draft'),
            ('done', 'Done'),
        ],
        string="Status Invoice",
    )

    # 🔥 NEW FIELD
    reference = fields.Char(string="Reference")

    # =========================
    # SELECT
    # =========================
    def _select_additional_fields(self):
        res = super()._select_additional_fields()
        res.update({
            'project_date_start': "s.project_date_start",
            'project_date_end': "s.project_date_end",
            'commitment_date': "s.commitment_date",

            'purchased_qty': "SUM(l.purchased_qty)",
            'purchased_amount': "SUM(l.purchased_amount)",
            'purchased_total': "SUM(l.purchased_amount)",

            # ✅ FIX هنا (Capital Field)
            'reference': 's."Reference"',

            # 🔥 Status Invoice
            'invoice_status_custom': """
                CASE 
                    WHEN s.invoice_status = 'invoiced' THEN 'done'
                    ELSE 'draft'
                END
            """,
        })
        return res

    # =========================
    # GROUP BY
    # =========================
    def _group_by_sale(self):
        res = super()._group_by_sale()
        res += """
            , s.project_date_start
            , s.project_date_end
            , s.commitment_date
            , s.invoice_status
            , s."Reference"
        """
        return res