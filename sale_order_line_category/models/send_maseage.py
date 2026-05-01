from odoo import models, _


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def write(self, vals):
        trigger_fields = {"product_uom_qty", "duration"}
        should_notify = bool(trigger_fields.intersection(vals.keys()))

        lines_data = []

        # =========================
        # 📦 جمع البيانات قبل التعديل
        # =========================
        if should_notify:
            for line in self:
                if line.product_id and line.product_id.categ_id and line.order_id:
                    lines_data.append({
                        "order": line.order_id,
                        "category": line.product_id.categ_id,
                        "product": line.product_id,
                    })

        # =========================
        # 📝 تنفيذ التعديل الأساسي
        # =========================
        res = super().write(vals)

        if not should_notify:
            return res

        Task = self.env["project.task"]
        processed = set()

        for data in lines_data:
            order = data["order"]
            categ = data["category"]
            product = data["product"]

            key = (order.id, categ.id, product.id)
            if key in processed:
                continue
            processed.add(key)

            # =========================
            # 💬 1. رسالة في الـ SO فقط
            # =========================
            order.message_post(
                body=_(
                    "Quantity/Duration updated for product: %s (Category: %s)"
                ) % (product.display_name, categ.display_name),
                subtype_xmlid="mail.mt_comment",
            )

            # =========================
            # 🔎 2. هات التاسك
            # =========================
            task = Task.search([
                ("project_id", "=", order.project_id.id),
                ("product_categ_id", "=", categ.id),
            ], limit=1)

            if not task:
                continue

            # =========================
            # 👤 3. المسؤول فقط
            # =========================
            user = categ.responsible_user_id
            if not user:
                continue

            # =========================
            # 🔁 4. منع التكرار
            # =========================
            old_activities = self.env["mail.activity"].search([
                ("res_model", "=", "project.task"),
                ("res_id", "=", task.id),
                ("summary", "=", "Sales Update"),
            ])
            old_activities.unlink()

            # =========================
            # 📌 5. إنشاء Activity لشخص واحد فقط
            # =========================
            task.with_context(mail_create_nosubscribe=True).activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=user.id,
                summary=_("Sales Update"),
                note=_(
                    "Quantity or Duration updated in Sales Order %s for product %s"
                ) % (order.name, product.display_name),
            )

        return res