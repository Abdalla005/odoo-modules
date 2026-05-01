from odoo import models, api
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _get_main_analytic_id(self, analytic_distribution):
        if not analytic_distribution:
            return False
        items = [(int(k), v) for k, v in analytic_distribution.items() if v]
        if not items:
            return False
        items.sort(key=lambda x: x[1], reverse=True)
        return items[0][0]

    def action_confirm(self):
        res = super().action_confirm()

        MoveLine = self.env["stock.move.line"]
        Lot = self.env["stock.lot"]

        for order in self:
            pickings = order.picking_ids.filtered(
                lambda p: p.picking_type_code == "outgoing" and p.state not in ("done", "cancel")
            )

            for picking in pickings:
                prefix = order.name or picking.origin or picking.name

                for move in picking.move_ids_without_package.filtered(lambda m: m.product_id.tracking == "serial"):
                    qty = int(move.product_uom_qty or 0)
                    if qty <= 0:
                        continue

                    # لو already اتعمل assign قبل كده ما نكرر
                    if move.lot_ids or move.move_line_ids.filtered(lambda ml: ml.lot_id):
                        continue

                    # ✅ هات مشروع سطر البيع (analytic)
                    analytic_id = False
                    if move.sale_line_id:
                        analytic_id = self._get_main_analytic_id(move.sale_line_id.analytic_distribution)

                    lots = self.env["stock.lot"]

                    for i in range(1, qty + 1):
                        product_tag = move.product_id.default_code or str(move.product_id.id)
                        lot_name = f"{prefix}-{product_tag}-{i}"

                        lot = Lot.search([
                            ("name", "=", lot_name),
                            ("product_id", "=", move.product_id.id),
                            ("company_id", "=", picking.company_id.id),
                        ], limit=1)

                        if not lot:
                            lot = Lot.create({
                                "name": lot_name,
                                "product_id": move.product_id.id,
                                "company_id": picking.company_id.id,
                                "analytic_account_id": analytic_id,
                            })
                        else:
                            if analytic_id and not lot.analytic_account_id:
                                lot.analytic_account_id = analytic_id

                        lots |= lot

                        # ✅ نعمل move line بس بكمية صفر (مش Done ومش Reserved)
                        MoveLine.create({
                            "picking_id": picking.id,
                            "move_id": move.id,
                            "product_id": move.product_id.id,
                            "product_uom_id": move.product_uom.id,
                            "location_id": move.location_id.id,
                            "location_dest_id": move.location_dest_id.id,
                            "quantity": 0.0,   # ✅ reserved = 0
                            "qty_done": 0.0,   # ✅ done = 0
                            "lot_id": lot.id,
                        })

                    # ✅ يعبّي Serial Numbers tags
                    if lots:
                        move.sudo().write({"lot_ids": [(6, 0, lots.ids)]})

                    # ✅ أهم سطر: شيل أي Reservation اتعمل تلقائيًا
                    # (عشان عمود Quantity يبقى 0)
                    try:
                        move._do_unreserve()
                    except Exception:
                        try:
                            picking.action_unreserve()
                        except Exception:
                            # لو النسخة/الموديولات غيرت الاسم، هنسيبها بدون كسر النظام
                            pass

        return res


