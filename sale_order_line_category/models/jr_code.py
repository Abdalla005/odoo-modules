from odoo import models, fields, api
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    # =========================
    # FIELDS
    # =========================
    jr_code = fields.Char(string="JR Code", tracking=True)
    customer_po_number = fields.Char(string="Customer PO Number", tracking=True)

    # =========================
    # UNIQUE CONSTRAINTS
    # =========================
    @api.constrains('jr_code', 'partner_id')
    def _check_unique_jr_code_per_customer(self):
        for rec in self:
            if not rec.jr_code or not rec.partner_id:
                continue

            existing = self.search([
                ('id', '!=', rec.id),
                ('jr_code', '=', rec.jr_code),
                ('partner_id', '=', rec.partner_id.id),
                ('state', '!=', 'cancel')
            ], limit=1)

            if existing:
                raise ValidationError(
                    f"JR Code '{rec.jr_code}' already used for this customer!"
                )

    @api.constrains('customer_po_number', 'partner_id')
    def _check_unique_customer_po(self):
        for rec in self:
            if not rec.customer_po_number or not rec.partner_id:
                continue

            existing = self.search([
                ('id', '!=', rec.id),
                ('customer_po_number', '=', rec.customer_po_number),
                ('partner_id', '=', rec.partner_id.id),
                ('state', '!=', 'cancel')
            ], limit=1)

            if existing:
                raise ValidationError(
                    f"Customer PO '{rec.customer_po_number}' already used for this customer!"
                )

    # =========================
    # CREATE INVOICE (MERGED)
    # =========================
    def _create_invoices(self, grouped=False, final=False, date=None):

        # 🔒 Validation قبل الإنشاء
        for order in self:
            if not order.jr_code:
                raise ValidationError("Please enter JR Code before creating invoice.")
            if not order.customer_po_number:
                raise ValidationError("Please enter Customer PO Number before creating invoice.")

        invoices = super()._create_invoices(grouped, final, date)

        # 🔄 نقل القيم للـ invoices
        for order in self:
            for inv in invoices:
                if order in inv.invoice_line_ids.mapped('sale_line_ids.order_id'):
                    inv.jr_code = order.jr_code
                    inv.customer_po_number = order.customer_po_number

        return invoices

    # =========================
    # WRITE (MERGED)
    # =========================
    def write(self, vals):

        # 🔒 Validation قبل التعديل
        if 'jr_code' in vals or 'customer_po_number' in vals:
            for order in self:
                invoices = order.invoice_ids.filtered(lambda i: i.state != 'cancel')

                # ❌ منع حذف JR Code
                if 'jr_code' in vals and invoices and not vals.get('jr_code'):
                    raise ValidationError(
                        "You cannot remove JR Code after invoice creation!"
                    )

                # ❌ منع حذف Customer PO
                if 'customer_po_number' in vals and invoices and not vals.get('customer_po_number'):
                    raise ValidationError(
                        "You cannot remove Customer PO Number after invoice creation!"
                    )

        res = super().write(vals)

        # 🔄 Sync مع invoices
        if 'jr_code' in vals or 'customer_po_number' in vals:
            for order in self:
                invoices = order.invoice_ids.filtered(lambda i: i.state != 'cancel')

                for inv in invoices:
                    if 'jr_code' in vals:
                        inv.jr_code = order.jr_code
                    if 'customer_po_number' in vals:
                        inv.customer_po_number = order.customer_po_number

        return res


# =========================
# ACCOUNT MOVE
# =========================
class AccountMove(models.Model):
    _inherit = "account.move"

    jr_code = fields.Char(string="JR Code", readonly=True)
    customer_po_number = fields.Char(string="Customer PO Number", readonly=True)