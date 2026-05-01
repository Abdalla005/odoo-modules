from odoo import models, _

class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def write(self, vals):
        trigger_fields = {"unit"}
        should_notify = bool(trigger_fields.intersection(vals.keys()))

        tasks_map = {}

        if should_notify:
            Task = self.env["project.task"]

            for line in self:
                tasks = Task.search([
                    ("sale_order_line_ids", "in", line.id)
                ])

                if tasks:
                    tasks_map[line.id] = tasks

        res = super().write(vals)

        if not should_notify:
            return res

        for line in self:
            tasks = tasks_map.get(line.id)
            if not tasks:
                continue

            order = line.order_id

            for task in tasks:
                # ✅ 1. message في الـ Task
                task.message_post(
                    body=_("Unit Budget Cost has been updated."),
                    subtype_xmlid="mail.mt_comment",
                )

            # ✅ 2. Activity في الـ SO (للي عمل create من الشاتر)
            if order:
                # 🔥 نجيب creator من الشاتر
                message = self.env["mail.message"].search([
                    ("model", "=", "sale.order"),
                    ("res_id", "=", order.id),
                ], order="id asc", limit=1)

                user = False
                if message and message.author_id:
                    user = message.author_id.user_ids[:1]

                if not user:
                    user = order.create_uid  # fallback

                self.env["mail.activity"].create({
                    "res_model_id": self.env["ir.model"]._get_id("sale.order"),
                    "res_id": order.id,
                    "user_id": user.id,
                    "summary": "Budget Updated",
                    "note": "Unit Budget Cost updated from Task (%s) for product %s" % (
                        task.name,
                        line.product_id.display_name,
                    ),
                    "activity_type_id": self.env.ref("mail.mail_activity_data_todo").id,
                })

        return res