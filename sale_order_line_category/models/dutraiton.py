from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    duration = fields.Float(string="Duration", default=1.0)

    effective_qty = fields.Float(
        string="Effective Qty",
        compute="_compute_effective_qty",
        store=True,
        readonly=True,
    )

    unit_budget = fields.Float(
        string="Unit Budget Cost",
        compute="_compute_unit_budget",
        store=True,
        readonly=True,
    )

    result_unit = fields.Float(
        string="Min S Price/unit",
        compute="_compute_result_unit",
        store=True,
        readonly=True,
    )

    @api.depends("budget_cost_result", "product_uom_qty", "duration")
    def _compute_result_unit(self):
        for line in self:
            qty = line.product_uom_qty or 0.0
            duration = line.duration or 1.0
            total_qty = qty * duration

            if not line.budget_cost_result:
                line.result_unit = 0.0
            else:
                line.result_unit = (
                    line.budget_cost_result / total_qty
                    if total_qty else 0.0
                )
    @api.depends("unit")
    def _compute_unit_budget(self):
        for line in self:
            line.unit_budget = line.unit or 0.0

    @api.depends("product_uom_qty", "duration")
    def _compute_effective_qty(self):
        for line in self:
            line.effective_qty = (line.product_uom_qty or 0.0) * (line.duration or 1.0)

    @api.constrains("duration")
    def _check_duration(self):
        for line in self:
            if line.duration is not None and line.duration <= 0:
                raise ValidationError(_("Duration لازم تكون أكبر من 0"))

    # ✅ مهم جدًا: خلي Amount بتاع السطر (price_subtotal/total/tax) يتحسب بـ effective_qty
    # وده اللي هيخليه يتحدث فورًا بدون Save
    @api.depends('product_uom_qty', 'discount', 'price_unit', 'tax_id', 'duration')
    def _compute_amount(self):
        for line in self:
            if line.display_type:
                line.price_subtotal = False
                line.price_tax = False
                line.price_total = False
                continue

            qty = line.effective_qty or 0.0
            price_unit = line.price_unit * (1 - (line.discount or 0.0) / 100.0)

            taxes_res = line.tax_id.compute_all(
                price_unit,
                currency=line.order_id.currency_id,
                quantity=qty,
                product=line.product_id,
                partner=line.order_id.partner_shipping_id,
            )

            line.update({
                'price_subtotal': taxes_res['total_excluded'],
                'price_tax': taxes_res['total_included'] - taxes_res['total_excluded'],
                'price_total': taxes_res['total_included'],
            })

    # ✅ ده مهم برضه في Odoo 18 عشان box totals + tax_totals widget يعتمدوا على effective_qty
    def _prepare_base_line_for_taxes_computation(self, **kwargs):
        res = super()._prepare_base_line_for_taxes_computation(**kwargs)
        if not self.display_type:
            res["quantity"] = self.effective_qty or 0.0
        return res

    # (اختياري) لو عندك procurement محتاج الكمية الفعالة
    def _get_qty_procurement(self, previous_product_uom_qty=False):
        qty = super()._get_qty_procurement(previous_product_uom_qty=previous_product_uom_qty)
        self.ensure_one()
        return qty * (self.duration or 1.0)
