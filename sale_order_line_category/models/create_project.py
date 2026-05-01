from odoo import models, _, fields
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = "sale.order"
    work_started_posted = fields.Boolean(
        string="Work Started Posted",
        default=False,
    )
    percentage_added = fields.Boolean(string="Percentage Added", default=False)

    def _create_project_and_tasks_from_categories(self):
        """إنشاء المشروع والتاسكات لكل كاتيجوري في الـ Sale Order مرة واحدة فقط."""

        Project = self.env["project.project"]
        Task = self.env["project.task"]

        for order in self:

            project = order.project_id

            # إنشاء المشروع إذا لم يوجد
            if not project:
                project_vals = {
                    "name": order.name,
                    "partner_id": order.partner_id.id,
                    "company_id": order.company_id.id,  # FIX
                }

                project = Project.create(project_vals)
                order.project_id = project

            categories = (
                order.order_line.mapped("product_id.categ_id")
                .filtered(lambda c: c)
            )

            if not categories:
                continue

            for categ in categories:

                cat_lines = order.order_line.filtered(
                    lambda l: l.product_id.categ_id == categ
                )

                pricing_date = False

                if cat_lines:
                    dates = [d for d in cat_lines.mapped("pricing_grace_date") if d]
                    if dates:
                        pricing_date = max(dates)

                existing_task = Task.search(
                    [
                        ("project_id", "=", project.id),
                        ("product_categ_id", "=", categ.id),
                    ],
                    limit=1,
                )

                if existing_task:
                    if pricing_date:
                        existing_task.pricing_grace_date = pricing_date

                    # ✅ هنا الصح
                    new_lines = cat_lines.filtered(
                        lambda l: l.id not in existing_task.sale_order_line_ids.ids
                    )

                    if new_lines:
                        existing_task.with_context(allow_so_sync=True).write({
                            "sale_order_line_ids": [(4, l.id) for l in new_lines]
                        })

                    continue

                task_vals = {
                    "name": categ.display_name or categ.name,
                    "project_id": project.id,
                    "sale_order_id": order.id,
                    "product_categ_id": categ.id,
                    "company_id": order.company_id.id,  # FIX
                }

                if categ.responsible_user_id:
                    task_vals["user_ids"] = [(6, 0, [categ.responsible_user_id.id])]

                if pricing_date:
                    task_vals["pricing_grace_date"] = pricing_date

                task = Task.create(task_vals)

                if categ.responsible_user_id:
                    task.activity_schedule(
                        "mail.mail_activity_data_todo",
                        user_id=categ.responsible_user_id.id,
                        summary=_("Add budget cost"),
                    )

    def action_confirm(self):

        for order in self:
            if not order.percentage_added:
                raise ValidationError(
                    _("You must click 'Add Percentage' before confirming this Sales Order.")
                )

        res = super().action_confirm()

        BudgetAnalytic = self.env["budget.analytic"]

        for order in self:

            if self.env.context.get("validate_analytic"):

                budget = BudgetAnalytic.search(
                    [("name", "=", order.name)],
                    limit=1,
                )

                if budget and getattr(budget, "state", False) == "draft":
                    budget.action_budget_confirm()

            project = order.project_id

            if project:

                vals = {}

                if order.project_date_start:
                    vals["date_start"] = order.project_date_start

                if order.project_date_end:
                    vals["date"] = order.project_date_end

                if vals:
                    project.write(vals)

                categories = order.order_line.mapped("product_id.categ_id").filtered(
                    lambda c: c.responsible_user_id
                )

                users = categories.mapped("responsible_user_id")

                for user in users:
                    MailActivity = self.env["mail.activity"]

                    for user in users:

                        # 🔍 check لو activity موجودة قبل كده
                        existing_activity = MailActivity.search([
                            ("res_model", "=", "project.project"),
                            ("res_id", "=", project.id),
                            ("user_id", "=", user.id),
                            ("summary", "=", "Work has started"),
                            ("activity_type_id", "=", self.env.ref("mail.mail_activity_data_todo").id),
                        ], limit=1)

                        # ❌ لو موجودة → متعملش واحدة جديدة
                        if existing_activity:
                            continue

                        # ✅ لو مش موجودة → اعملها
                        project.activity_schedule(
                            "mail.mail_activity_data_todo",
                            user_id=user.id,
                            summary=_("Work has started"),
                            note=_(
                                "Work has started for this project %s from Sales Order %s."
                            ) % (project.name, order.name),
                        )
        return res

    def action_keep_checked_lines(self):
        """بعد تنفيذ الزر الأساسي ننشئ المشروع والتاسكات"""

        res = super().action_keep_checked_lines()

        self._create_project_and_tasks_from_categories()
        self._remove_empty_category_sections()

        return res