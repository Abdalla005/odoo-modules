# -*- coding: utf-8 -*-
import logging
from odoo import models, fields
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    def _get_main_analytic_id(self, analytic_distribution):
        if not analytic_distribution:
            return False
        items = [(int(k), v) for k, v in analytic_distribution.items() if v]
        if not items:
            return False
        items.sort(key=lambda x: x[1], reverse=True)
        return items[0][0]

    def _project_prefix_from_analytic(self, analytic):
        """
        analytic.name مثال: '26022023 - abdullah'
        احنا محتاجين prefix اللي السيريال بيتبني عليه: '26022023'
        """
        name = (analytic.name or "").strip()
        if not name:
            return ""
        # خد أول توكن قبل المسافة (26022023)
        return name.split()[0].strip()

    def button_confirm(self):
        res = super().button_confirm()

        Lot = self.env["stock.lot"]
        MoveLine = self.env["stock.move.line"]
        Analytic = self.env["account.analytic.account"]

        for po in self:
            pickings = po.picking_ids.filtered(
                lambda p: p.picking_type_code == "incoming" and p.state not in ("done", "cancel")
            )

            for picking in pickings:
                serial_moves = picking.move_ids_without_package.filtered(
                    lambda m: m.product_id.tracking == "serial"
                )

                for move in serial_moves:
                    pol = move.purchase_line_id
                    if not pol:
                        continue

                    analytic_id = self._get_main_analytic_id(pol.analytic_distribution)
                    if not analytic_id:
                        continue

                    analytic = Analytic.browse(analytic_id)
                    prefix = self._project_prefix_from_analytic(analytic)
                    if not prefix:
                        raise UserError("The project name (Analytic) is empty, unable to determine the prefix for the serial numbers")

                    qty_needed = int(move.product_uom_qty or 0)
                    if qty_needed <= 0:
                        continue

                    # لو already متعبّي
                    if move.move_line_ids.filtered(lambda ml: ml.lot_id):
                        continue

                    # امسح الافتراضي الفاضي عشان ما تضاعفش
                    empty_mls = move.move_line_ids.filtered(
                        lambda ml: not ml.lot_id and (ml.qty_done or 0) == 0
                    )
                    if empty_mls:
                        empty_mls.unlink()

                    # ✅ هات كل Lots الخاصة بالمشروع "بالاسم" (prefix) للمنتج ده
                    # ✅ شركة مرنة: يا False يا نفس شركة الـ picking
                    project_lots = Lot.search([
                        ("product_id", "=", move.product_id.id),
                        ("name", "=ilike", f"{prefix}-%"),
                        "|",
                        ("company_id", "=", False),
                        ("company_id", "=", picking.company_id.id),
                    ], order="id asc")

                    if not project_lots:
                        raise UserError(
                            "مفيش أي سيريالات متولدة للمشروع ده على المنتج ده.\n"
                            f"المنتج: {move.product_id.display_name}\n"
                            f"المشروع: {analytic.display_name}\n"
                            f"المفروض السيريال يبدأ بـ: {prefix}-\n"
                        )

                    # ✅ استبعد اللي اتاخد قبل كده في أي Incoming (حتى لو draft/ready/done)
                    used_in_incoming_ids = set(MoveLine.search([
                        ("lot_id", "in", project_lots.ids),
                        ("picking_id.picking_type_code", "=", "incoming"),
                        ("picking_id.state", "not in", ("cancel",)),
                    ]).mapped("lot_id").ids)

                    remaining_lots = project_lots.filtered(lambda l: l.id not in used_in_incoming_ids)
                    remaining_count = len(remaining_lots)
                    total_count = len(project_lots)
                    purchased_before = total_count - remaining_count

                    _logger.warning(
                        "PO by NAME: project=%s prefix=%s product=%s total=%s purchased_before=%s remaining=%s needed=%s",
                        analytic.display_name, prefix, move.product_id.id,
                        total_count, purchased_before, remaining_count, qty_needed
                    )

                    # ✅ لو المطلوب أكبر من المتبقي: وقف
                    if qty_needed > remaining_count:
                        raise UserError(
                            "خلاص — انت طالب أكتر من السيريالات المتاحة للمشروع ده.\n"
                            f"المنتج: {move.product_id.display_name}\n"
                            f"المشروع: {analytic.display_name}\n"
                            f"إجمالي السيريالات للمشروع (بالاسم): {total_count}\n"
                            f"اتشترى قبل كده: {purchased_before}\n"
                            f"المتبقي: {remaining_count}\n"
                            f"المطلوب دلوقتي: {qty_needed}\n"
                        )

                    # ✅ خد أول N بالترتيب
                    selected_lots = remaining_lots[:qty_needed]

                    # ✅ (اختياري) اقفلهم على المشروع في lot نفسه عشان يبقى رسمي
                    # لو انت لسه عايز تعتمد على analytic_account_id بعد كده
                    selected_lots.filtered(lambda l: not l.analytic_account_id).write({
                        "analytic_account_id": analytic_id
                    })

                    created_lots = self.env["stock.lot"]
                    for lot in selected_lots:
                        MoveLine.create({
                            "picking_id": picking.id,
                            "move_id": move.id,
                            "product_id": move.product_id.id,
                            "product_uom_id": move.product_uom.id,
                            "location_id": move.location_id.id,
                            "location_dest_id": move.location_dest_id.id,
                            "quantity": 1.0,
                            "qty_done": 0.0,
                            "lot_id": lot.id,
                        })
                        created_lots |= lot

                    if created_lots:
                        move.sudo().write({"lot_ids": [(6, 0, created_lots.ids)]})

        return res


class StockLot(models.Model):
    _inherit = "stock.lot"

    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Project",
        index=True,
    )
