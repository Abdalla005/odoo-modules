from odoo import models, _
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def action_load_project_serials(self):
        self.ensure_one()

        if self.picking_type_code != "outgoing":
            return

        if not self.sale_id:
            raise UserError(_("No Sale Order linked."))

        # لازم السيلز تكون confirmed
        if self.sale_id.state not in ("sale", "done"):
            raise UserError(_("You must confirm the Sale Order first."))

        MoveLine = self.env["stock.move.line"]
        Lot = self.env["stock.lot"]
        Quant = self.env["stock.quant"]

        for move in self.move_ids_without_package:

            if move.product_id.tracking != "serial":
                continue

            sale_line = move.sale_line_id
            if not sale_line or not sale_line.analytic_distribution:
                continue

            # أهم analytic
            items = [(int(k), v) for k, v in sale_line.analytic_distribution.items() if v]
            items.sort(key=lambda x: x[1], reverse=True)
            analytic_id = items[0][0]

            needed_qty = int(move.product_uom_qty or 0)
            if needed_qty <= 0:
                continue

            # ------------------------------------------
            # 1️⃣ السيريالات الخاصة بالمشروع فقط
            # ------------------------------------------
            project_lots = Lot.search([
                ("product_id", "=", move.product_id.id),
                ("analytic_account_id", "=", analytic_id),
                ("company_id", "=", self.company_id.id),
            ])

            if not project_lots:
                raise UserError(_("No serials found for this project."))

            # ------------------------------------------
            # 2️⃣ لازم يكون اتعملها Receipt Done
            # ------------------------------------------
            purchased_lots = MoveLine.search([
                ("lot_id", "in", project_lots.ids),
                ("location_dest_id.usage", "=", "internal"),
                ("picking_id.state", "=", "done"),
            ]).mapped("lot_id")

            if not purchased_lots:
                raise UserError(_("No validated purchase receipts found for this project."))

            # ------------------------------------------
            # 3️⃣ استبعد اللي اتباعت قبل كده
            delivered_lots = MoveLine.search([
                ("lot_id", "in", purchased_lots.ids),
                ("location_id.usage", "=", "internal"),
                ("location_dest_id.usage", "=", "customer"),
                ("picking_id.state", "=", "done"),
            ]).mapped("lot_id")

            remaining_lots = purchased_lots - delivered_lots

            # ------------------------------------------
            # 4️⃣ لازم تكون متاحة في نفس المخزن
            # ------------------------------------------
            available_lots = Quant.search([
                ("product_id", "=", move.product_id.id),
                ("lot_id", "in", remaining_lots.ids),
                ("location_id", "=", move.location_id.id),
                ("company_id", "=", self.company_id.id),
                ("available_quantity", ">", 0),
            ]).mapped("lot_id")

            if not available_lots:
                raise UserError(_("No available purchased serials for this project."))


            available_count = len(available_lots)

            if available_count == 0:
                continue  # مفيش حاجة ينزلها بس ما يوقعش السيستم

            qty_to_assign = min(needed_qty, available_count)

            selected_lots = available_lots[:qty_to_assign]

            move.move_line_ids.unlink()

            for lot in selected_lots:
                MoveLine.create({
                    "picking_id": self.id,
                    "move_id": move.id,
                    "product_id": move.product_id.id,
                    "product_uom_id": move.product_uom.id,
                    "location_id": move.location_id.id,
                    "location_dest_id": move.location_dest_id.id,
                    "quantity": 1.0,
                    "lot_id": lot.id,
                })

        self.action_assign()
