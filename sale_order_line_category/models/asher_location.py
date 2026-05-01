from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

class SaleOrderAsherLocationLine(models.Model):
    _name = "sale.order.asher.location.line"
    _description = "Asher Location Lines"
    _rec_name = "product_id"

    order_id = fields.Many2one("sale.order", required=True, ondelete="cascade")
    product_id = fields.Many2one("product.product", string="Product", required=True)

    quantity = fields.Float(string="Quantity")
    location = fields.Char(string="Location")
    @api.constrains("quantity", "product_id", "order_id")
    def _check_quantity_not_exceed_order_line(self):
        """Total qty of same product in Asher Location lines must not exceed qty in SO lines."""
        for rec in self:
            if not rec.order_id or not rec.product_id:
                continue

            # ✅ إجمالي كمية المنتج في Sales Order lines
            so_qty = sum(rec.order_id.order_line.filtered(
                lambda l: not l.display_type and l.product_id == rec.product_id
            ).mapped("product_uom_qty"))

            # ✅ إجمالي كمية المنتج في Asher Location lines
            asher_qty = sum(rec.order_id.asher_location_line_ids.filtered(
                lambda l: l.product_id == rec.product_id
            ).mapped("quantity"))

            if asher_qty > so_qty:
                raise ValidationError(_(
                    "Total quantity for product '%s' in Asher Location lines (%s) "
                    "cannot exceed Sales Order quantity (%s)."
                ) % (rec.product_id.display_name, asher_qty, so_qty))

from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    asher_location_line_ids = fields.One2many(
        "sale.order.asher.location.line",
        "order_id",
        string="Asher Location",
    )
    allowed_asher_product_ids = fields.Many2many(
        "product.product",
        compute="_compute_allowed_asher_products",
        string="Allowed Asher Products",
        store=False,
    )

    @api.depends("order_line.product_id", "order_line.display_type")
    def _compute_allowed_asher_products(self):
        category_name = "Field Operations Team"  # ✅ لو عايز فلترة كاتيجوري فقط

        for order in self:
            products = order.order_line.filtered(
                lambda l: not l.display_type
                          and l.product_id
                          and l.product_id.categ_id
                          and l.product_id.categ_id.name == category_name
            ).mapped("product_id")

            order.allowed_asher_product_ids = products

    def action_keep_checked_lines(self):
        res = super().action_keep_checked_lines()

        for order in self:
            order._sync_asher_location_lines_from_order_lines()

        return res

    def _sync_asher_location_lines_from_order_lines(self):
        """Sync Asher Location lines from SO lines BUT only for category = Field Operations Team"""
        category_name = "Field Operations Team"

        for order in self:
            # ✅ جلب المنتجات الموجودة في order lines بشرط الكاتيجوري فقط
            products = order.order_line.filtered(
                lambda l: not l.display_type
                          and l.product_id
                          and l.product_id.categ_id
                          and l.product_id.categ_id.name == category_name
            ).mapped("product_id")

            existing_products = order.asher_location_line_ids.mapped("product_id")
            missing_products = products - existing_products

            for product in missing_products:
                self.env["sale.order.asher.location.line"].create({
                    "order_id": order.id,
                    "product_id": product.id,
                    "quantity": 0.0,  # انت اللي تدخلها
                    "location": False,  # انت اللي تدخلها
                })
