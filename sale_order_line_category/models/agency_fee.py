from odoo import api, fields, models, _


class SaleOrder(models.Model):
    _inherit = "sale.order"

    agency_tax_id = fields.Many2one(
        "account.tax",
        string="Agency fees",
        domain="[('type_tax_use','in',('sale','none')), ('is_agency_tax','=',True)]",
        help="Select taxes marked as 'Agency Tax'. They will be applied to all lines automatically, "
             "and will be hidden from line taxes selection.",
    )

    def _add_agency_tax_to_lines(self):
        for order in self:
            if not order.agency_tax_id:
                continue
            agency_tax = order.agency_tax_id
            for line in order.order_line:
                if line.display_type:
                    continue
                # ✅ ضيفها بدون ما تمسح ضرايب السطر
                if agency_tax not in line.tax_id:
                    line.tax_id = [(6, 0, (line.tax_id | agency_tax).ids)]

    def _remove_agency_tax_from_lines(self, old_tax):
        for order in self:
            if not old_tax:
                continue
            for line in order.order_line:
                if line.display_type:
                    continue
                # ✅ شيل بس ضريبة الهيدر وسيب الباقي
                if old_tax in line.tax_id:
                    line.tax_id = [(6, 0, (line.tax_id - old_tax).ids)]

    @api.onchange("agency_tax_id")
    def _onchange_agency_tax_id(self):
        for order in self:
            old = order._origin.agency_tax_id if order._origin and order._origin.id else self.env["account.tax"]
            # ✅ شيل القديم (حتى لو الجديد False)
            if old and old != order.agency_tax_id:
                order._remove_agency_tax_from_lines(old)
            # ✅ ضيف الجديد (لو موجود فقط)
            if order.agency_tax_id:
                order._add_agency_tax_to_lines()

    @api.onchange("order_line")
    def _onchange_order_line_keep_agency_tax(self):
        # ✅ لو اتضاف line جديد بعد اختيار الضريبة، يضيفها عليه تلقائيًا
        if self.agency_tax_id:
            self._add_agency_tax_to_lines()

    def write(self, vals):
        old_tax_by_order = {o.id: o.agency_tax_id for o in self}
        res = super().write(vals)

        if "agency_tax_id" in vals:
            for order in self:
                old = old_tax_by_order.get(order.id)
                new = order.agency_tax_id

                # ✅ شيل القديم (حتى لو الجديد اتشال)
                if old and old != new:
                    order._remove_agency_tax_from_lines(old)

                # ✅ ضيف الجديد لو موجود
                if new:
                    order._add_agency_tax_to_lines()

        if "order_line" in vals:
            # ✅ ضيف agency tax على السطور الجديدة فقط (بدون لمس باقي الضرائب)
            for order in self:
                if order.agency_tax_id:
                    order._add_agency_tax_to_lines()

        return res

    @api.model_create_multi
    def create(self, vals_list):
        orders = super().create(vals_list)
        orders._add_agency_tax_to_lines()
        return orders


class AccountTax(models.Model):
    _inherit = "account.tax"

    is_agency_tax = fields.Boolean(
        string="Agency Tax (Header Only)",
        help="If checked: this tax can be selected only from the Sale Order header field "
             "and will be hidden from line taxes selection.",
    )

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        args = list(args or [])
        ctx = self.env.context

        # ✅ لو البحث من tax_id بتاع سطور البيع -> امنع agency taxes
        if ctx.get("hide_agency_tax_from_line"):
            args += [("is_agency_tax", "=", False)]

        # ✅ لو البحث من field الهيدر -> اعرض agency taxes فقط
        if ctx.get("only_agency_tax_in_header"):
            args += [("is_agency_tax", "=", True)]

        return super().name_search(name=name, args=args, operator=operator, limit=limit)
