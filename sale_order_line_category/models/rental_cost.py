from odoo import models, api, fields


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    is_manual_unit = fields.Boolean(default=False)

    def _is_rental_category(self, categ):
        while categ:
            if categ.name == "Rentals & Logistics":
                return True
            categ = categ.parent_id
        return False
    def _apply_rental_cost(self):
        for line in self:
            if not line.product_id or line.is_manual_unit:
                continue

            if self._is_rental_category(line.product_id.categ_id):
                line.update({
                    'unit': line.product_id.standard_price
                })

    @api.model
    def create(self, vals):
        record = super().create(vals)
        record._apply_rental_cost()
        return record

    def write(self, vals):
        # 👇 لو اليوزر عدل unit → نخليه manual
        if 'unit' in vals:
            vals['is_manual_unit'] = True

        res = super().write(vals)

        # 👇 متطبقش cost لو user عدل بإيده
        if 'unit' not in vals:
            self._apply_rental_cost()

        return res

    @api.onchange("product_id")
    def _onchange_product(self):
        if self.product_id and self._is_rental_category(self.product_id.categ_id):
            self.unit = self.product_id.standard_price
            self.is_manual_unit = False