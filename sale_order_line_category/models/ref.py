from odoo import models, fields, api
from odoo.exceptions import UserError
from odoo.exceptions import ValidationError


class ResPartner(models.Model):
    _inherit = "res.partner"
    x_trade_count = fields.Integer(string="Trade Count", default=0, readonly=True)
    x_client_ref = fields.Char(string="Client Number", copy=False)

    _sql_constraints = [
        ('unique_client_ref', 'unique(x_client_ref)', 'Client Number must be unique!')
    ]
    is_customer_numbered = fields.Boolean(string="Use Client Number")

    @api.onchange('category_id')
    def _onchange_category_customer(self):
        for rec in self:
            if rec.category_id.filtered(lambda c: c.name.lower() == 'customer'):
                rec.is_customer_numbered = True

                # 🔥 generate number فورًا
                if not rec.x_client_ref:
                    self.env.cr.execute("""
                        SELECT MAX(CAST(x_client_ref AS INTEGER)) 
                        FROM res_partner
                        WHERE x_client_ref ~ '^[0-9]+$'
                    """)
                    result = self.env.cr.fetchone()[0]
                    new_number = (result or 0) + 1

                    rec.x_client_ref = str(new_number)

            else:
                rec.is_customer_numbered = False
                rec.x_client_ref = False
    @api.constrains('x_client_ref', 'is_customer_numbered')
    def _check_client_ref_allowed(self):
        for rec in self:
            if rec.x_client_ref and not rec.is_customer_numbered:
                raise ValidationError("You cannot set Client Number unless 'Use Client Number' is enabled.")

    @api.model
    def create(self, vals):

        if vals.get('is_customer_numbered'):

            if not vals.get('x_client_ref'):
                self.env.cr.execute("""
                    SELECT MAX(CAST(x_client_ref AS INTEGER)) 
                    FROM res_partner
                    WHERE x_client_ref ~ '^[0-9]+$'
                """)
                result = self.env.cr.fetchone()[0]

                new_number = (result or 0) + 1

                vals['x_client_ref'] = str(new_number)

        else:
            vals['x_client_ref'] = False

        return super().create(vals)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    x_custom_ref = fields.Char(string="Customer Ref", readonly=True, copy=False)

    @api.model
    def create(self, vals):

        partner_id = vals.get("partner_id")
        if partner_id:
            partner = self.env["res.partner"].browse(partner_id)

            if not partner.x_client_ref:
                raise UserError("Please enter Client Number in the Customer form first!")

            today = fields.Date.today()
            yy = today.strftime("%y")
            mm = today.strftime("%m")

            # زيادة العداد قبل إنشاء order
            partner.sudo().write({"x_trade_count": partner.x_trade_count + 1})

            new_ref = f"{yy}{mm}{partner.x_client_ref}{partner.x_trade_count}"

            # ✅ أهم حاجة: نحط الاسم في vals قبل create
            vals["name"] = new_ref

            # نخزنه كمان في الحقل الإضافي
            vals["x_custom_ref"] = new_ref

        return super(SaleOrder, self).create(vals)