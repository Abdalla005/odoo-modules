from odoo import models,_

class MailActivity(models.Model):
    _inherit = "mail.activity"

    def action_done(self, *args, **kwargs):
        # ✅ خزّن البيانات قبل super لأن super بيحذف/يقفل activity
        acts_data = []
        for act in self:
            acts_data.append({
                "res_model": act.res_model,
                "res_id": act.res_id,
                "summary": (act.summary or "").strip().lower(),
                "note": (act.note or "").strip().lower(),
            })

        # ✅ نفّذ Done الأساسي
        res = super().action_done(*args, **kwargs)

        Task = self.env["project.task"]
        SaleOrder = self.env["sale.order"]

        for data in acts_data:
            # لازم activity تكون على Task
            if data["res_model"] != "project.task" or not data["res_id"]:
                continue

            task = Task.browse(data["res_id"]).exists()
            if not task or not task.project_id:
                continue

            # ✅ الشرط الصحيح (بدل keep)
            # activity summary = Add budget cost
            if data["summary"] != "add budget cost":
                continue

            # ✅ هات الـ SO المرتبط بنفس project_id
            sale_orders = SaleOrder.search([("project_id", "=", task.project_id.id)])
            for so in sale_orders:
                so.sudo().message_post(
                    body=_("Pricing Completed"),
                    subtype_xmlid="mail.mt_comment",
                )

        return res

    def action_feedback(self, feedback=False, attachment_ids=None):
        # نمسك فقط Activities الخاصة بالمشروع وعنوانها Work has started
        targets = []
        for a in self:
            if a.res_model == "project.project" and (a.summary or "") == "Work has started":
                targets.append({"activity_id": a.id, "project_id": a.res_id})

        # نفّذ الإغلاق لكن بكونتكست يمنع كتابة رسالة على الـ record
        # (بيمنع "To-Do done..." في الـ chatter)
        res = super(MailActivity, self.with_context(mail_activity_quick_update_no_post=True)).action_feedback(
            feedback=feedback, attachment_ids=attachment_ids
        )

        if not targets:
            return res

        SaleOrder = self.env["sale.order"].sudo()

        # اكتب رسالة في الـ Sales Order المرتبط بالمشروع
        for t in targets:
            orders = SaleOrder.search([("project_id", "=", t["project_id"])])
            for order in orders:
                order.message_post(
                    body="Work has been started.",
                    message_type="comment",
                    subtype_xmlid="mail.mt_note",
                )

        return res