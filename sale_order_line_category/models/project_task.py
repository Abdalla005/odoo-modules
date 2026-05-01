from odoo import models, fields, api, _
from odoo.exceptions import ValidationError



class ProjectTask(models.Model):
    _inherit = "project.task"

    sale_order_id = fields.Many2one(
        "sale.order",
        string="Sale Order",
        tracking=1
    )

    product_categ_id = fields.Many2one(
        "product.category",
        string="Product Category",
        tracking=1
    )

    sale_order_line_ids = fields.Many2many(
        "sale.order.line",
        "project_task_sale_order_line_rel",  # جدول الربط
        "task_id",
        "sale_line_id",
        string="Category Products",
        compute="_compute_sale_order_line_ids",
        store=True,
        readonly=False,
        tracking=1
    )

    budget_cost = fields.Float(string="Total Budget Cost" )
    pricing_grace_date = fields.Date(
        string="Pricing Grace Period",
        help="Pricing grace period copied from Sales Order."
        ,tracking=1
    )

    # ✅ فترة سماح التنفيذ – دي اللي هتحطها من التاسك
    execution_grace_date = fields.Date(
        string="Execution Grace Period",
        help="Execution grace period to be pushed back to Sales Order."
        ,tracking=1
    )

    start_date = fields.Date(
        string="Start Date",
        related="project_id.date_start",
        store=True,
        tracking=1
    )
    end_date = fields.Date(
        string="End Date",
        related="project_id.date",
        store=True,
        tracking=1
    )
    deadline = fields.Date(
        string="Deadline",
        related="project_id.date",   # أو خليه مستقل لو تحب
        store=True,
        tracking=1
    )
    is_budget_locked = fields.Boolean(
        string="Budget Locked",
        default=False,
        tracking=1
    )
    delivery_date = fields.Date(
        string="Delivery Date",
        tracking=1
    )
    execution_duration = fields.Float(
        string="Execution Duration",
        tracking=1
    )

    @api.depends("sale_order_line_ids.duration")
    def _compute_duration_from_so(self):
        for task in self:
            if task.sale_order_line_ids:
                task.duration = sum(task.sale_order_line_ids.mapped("duration"))
            else:
                task.duration = 0.0

    def write(self, vals):
        commands = vals.get("sale_order_line_ids")

        # ✅ NEW
        allow_sync = self.env.context.get("allow_so_sync")

        if commands and not allow_sync:
            forbidden = False
            trying_to_change_budget_cost = False

            for cmd in commands:
                if not isinstance(cmd, (list, tuple)) or not cmd:
                    continue

                op = cmd[0]

                if op in (0, 2, 3, 4, 5, 6):
                    forbidden = True
                    break

                if op == 1:
                    data = cmd[2] if len(cmd) > 2 and isinstance(cmd[2], dict) else {}

                    if "budget_cost" in data or "unit" in data:
                        trying_to_change_budget_cost = True

                    allowed = {"budget_cost", "unit", "execution_duration", "execution_grace_date"}
                    if not data or any(k not in allowed for k in data.keys()):
                        forbidden = True
                        break

            if forbidden:
                raise ValidationError(_(
                    "You are not allowed to add, delete, or modify products from here.\n"
                    "Only the 'Budget Cost' field can be edited.\n"
                    "Please make any other changes from the Sales Order."
                ))
            if trying_to_change_budget_cost and any(self.mapped("is_budget_locked")):
                raise ValidationError(_(
                    "Budget Cost is locked for this task.\n"
                    "Please ask an authorized user to unlock it first."
                ))

        return super().write(vals)

    def action_lock_budget(self):
        for task in self:
            task.is_budget_locked = True

    def action_unlock_budget(self):
        for task in self:
            task.is_budget_locked = False

    def action_push_execution_grace_to_so(self):

        for task in self:

            # ❌ 1) لازم Execution Date موجود
            if not task.execution_grace_date:
                raise ValidationError(_(
                    "You cannot click this button before entering the Execution Grace Date."
                ))

            # ❌ 2) لازم كل لاين فيه Execution Duration
            if task.sale_order_line_ids:
                missing_duration = task.sale_order_line_ids.filtered(
                    lambda l: not l.execution_duration or l.execution_duration == 0
                )

                if missing_duration:
                    products = "\n".join(
                        "- %s" % (l.product_id.display_name or l.name)
                        for l in missing_duration
                    )

                    raise ValidationError(_(
                        "You cannot push because some lines are missing Execution Duration:\n%s"
                    ) % products)

            # ✅ 3) نقل البيانات للـ Sale Lines
            for line in task.sale_order_line_ids:
                line.with_context(allow_so_sync=True).write({
                    "execution_grace_date": task.execution_grace_date,
                    "execution_duration": line.execution_duration,
                })
            # ✅ 4) قفل Activities
            activities = task.activity_ids.filtered(
                lambda a: a.res_id == task.id and a.active
            )

            for act in activities:
                act.action_done()

            # ✅ 5) Lock Budget
            task.action_lock_budget()

        return True
    def action_sync_budget_cost(self):
        for task in self:
            # 1) سطور الأوردر
            if task.sale_order_line_ids:
                task.sale_order_line_ids.write({
                    "budget_cost": task.budget_cost
                })

            # 2) سطور البادجت الأصلية
            budget_lines = self.env['budget.line'].search([
                ('task_id', '=', task.id)
            ])
            budget_lines.write({'budget_cost': task.budget_cost})

            # 3) سطور التاب الجديدة
            project_lines = self.env['budget.project.line'].search([
                ('task_id', '=', task.id)
            ])
            project_lines.write({'budget_cost': task.budget_cost})

    @api.depends("sale_order_id", "product_categ_id", "project_id")
    def _compute_sale_order_line_ids(self):
        SaleOrder = self.env["sale.order"]
        for task in self:
            lines = self.env["sale.order.line"].browse()

            # 1) هات الـ SO المربوط بالتاسك أو اللي رابط نفس البروجيكت
            order = task.sale_order_id
            if not order and task.project_id:
                order = SaleOrder.search(
                    [("project_id", "=", task.project_id.id)],
                    limit=1,
                )

            if order and task.product_categ_id:
                # 2) هات اللاينز اللي كاتيجوري المنتج فيها = كاتيجوري التاسك
                lines = order.order_line.filtered(
                    lambda l: l.product_id.categ_id == task.product_categ_id
                )

            task.sale_order_line_ids = lines

    @api.constrains("budget_cost")
    def _check_budget_cost_not_exceed_project_budget(self):
        """مجموع budget_cost لكل تاسكات البروجيكت مايزيدش عن البادجت الكلي."""
        for task in self:
            # لو مفيش بروجيكت او الفيلد فاضي نعدّي
            if not task.project_id:
                continue

            # هات البادجت المرتبط بالبروجيكت
            budget = self.env["budget.analytic"].search(
                [("project_id", "=", task.project_id.id)],
                limit=1,
            )
            if not budget:
                # لو مفيش Budget للمشروع نعدّي (أو ممكن تعمل ValidationError حسب ما تحب)
                continue

            # إجمالي اللي متوزع على كل التاسكات لنفس البروجيكت
            all_tasks = self.search([("project_id", "=", task.project_id.id)])
            total_cost = sum(all_tasks.mapped("budget_cost"))

            # إجمالي البادجت المتاح من budget_line_ids (غالباً عندك كده) :contentReference[oaicite:1]{index=1}
            project_budget = sum(budget.budget_line_ids.mapped("budget_amount"))

            if total_cost > project_budget:
                raise ValidationError(_(
                    "The total cost of the project products (%(total).2f) "
                    "exceeds the allowed project budget (%(budget).2f) for project '%(project)s'."
                ) % {
                                          "total": total_cost,
                                          "budget": project_budget,
                                          "project": task.project_id.display_name,
                                      })