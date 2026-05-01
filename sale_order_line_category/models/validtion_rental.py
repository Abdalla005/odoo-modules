from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools.translate import _


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    is_equipment_rental = fields.Boolean(
        compute="_compute_is_equipment_rental",
        store=True,
    )

    @api.depends("order_id.order_line.display_type", "order_id.order_line.sequence", "order_id.order_line.name")
    def _compute_is_equipment_rental(self):
        target_section = "Equipment rentals"  # نفس الاسم المستخدم في action_keep_checked_lines

        # تجميع السطور حسب order_id لمعالجة كل طلب مرة واحدة
        lines_by_order = {}
        for line in self:
            if line.order_id.id not in lines_by_order:
                lines_by_order[line.order_id.id] = {
                    'order': line.order_id,
                    'lines': []
                }
            lines_by_order[line.order_id.id]['lines'].append(line)

        # معالجة كل طلب على حدة
        for order_data in lines_by_order.values():
            order = order_data['order']
            if not order:
                continue

            # البحث عن الأقسام وبنودها بنفس طريقة action_keep_checked_lines
            current_section = None
            section_lines_map = {}

            # فرز البنود بنفس الطريقة
            for line in order.order_line.sorted(lambda x: (x.sequence, x.id)):
                if line.display_type == "line_section":
                    # FIX: لو الـ section ليه parent path زي "A / B / Equipment rentals" نقارن على آخر جزء
                    section_name = (line.name or "").strip()

                    # إذا كان القسم فيه / نأخذ الجزء الأخير فقط
                    if "/" in section_name:
                        # نأخذ الجزء الأخير بعد آخر /
                        last_part = section_name.split("/")[-1].strip()
                        current_section = last_part
                    else:
                        current_section = section_name

                    # نبدأ مجموعة جديدة لهذا القسم
                    section_lines_map[current_section] = []
                    continue

                if not line.display_type:
                    # إضافة البند للقسم الحالي
                    if current_section and current_section in section_lines_map:
                        section_lines_map[current_section].append(line)

            # الآن نحدد أي البنود تنتمي لـ "Equipment rentals"
            rental_lines = section_lines_map.get(target_section, [])
            rental_line_ids = {line.id for line in rental_lines}

            # تحديث حقل is_equipment_rental
            for line in order_data['lines']:
                if not line.display_type and line.id in rental_line_ids:
                    line.is_equipment_rental = True
                else:
                    line.is_equipment_rental = False

    def _action_launch_stock_rule(self, previous_product_uom_qty=False):
        lines = self.filtered(lambda l: not l.is_equipment_rental)
        if not lines:
            return True
        return super(SaleOrderLine, lines)._action_launch_stock_rule(
            previous_product_uom_qty=previous_product_uom_qty
        )