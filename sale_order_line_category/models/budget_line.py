from odoo import models, fields, api,_
from odoo.exceptions import ValidationError

class BudgetProjectLine(models.Model):
    _name = "budget.project.line"
    _description = "Budget Project Line"

    budget_analytic_id = fields.Many2one(
        "budget.analytic",
        string="Budget",
        ondelete="cascade",
    )

    task_id = fields.Many2one(
        "project.task",
        string="Task / Category",
    )
    product_ids = fields.Many2one(
        "product.product",
        string="Products",
    )

    budget_cost = fields.Float(
        string="Total Budget Cost",
        compute="_compute_budget_cost",
        inverse="_inverse_budget_cost",
        store=True,
        readonly=False,
    )


    @api.depends("product_ids", "task_id.sale_order_line_ids.budget_cost")
    def _compute_budget_cost(self):
        """
        يخلي budget_cost في budget.project.line يقرأ القيمة من
        sale.order.line.budget_cost لنفس الـ product داخل نفس الـ task
        """
        for line in self:
            cost = 0.0
            if line.task_id and line.product_ids:
                sol = line.task_id.sale_order_line_ids.filtered(
                    lambda l: l.product_id == line.product_ids
                )
                if sol:
                    # لو فيه كذا لاين لنفس المنتج نختار أول واحد
                    cost = sol[0].budget_cost
            line.budget_cost = cost

    def _inverse_budget_cost(self):
        """
        لو عدلت الـ Budget Cost من شاشة البادجت:
        يكتب نفس القيمة على sale.order.line.budget_cost
        → وبالتبعية هتظهر في شاشة الـ Task برضه.
        """
        for line in self:
            if not (line.task_id and line.product_ids):
                continue
            sol = line.task_id.sale_order_line_ids.filtered(
                lambda l: l.product_id == line.product_ids
            )
            if sol:
                sol.write({"budget_cost": line.budget_cost})


class BudgetAnalytic(models.Model):
    _inherit = "budget.analytic"

    # Project و Budgeted على مستوى الـ Budget نفسه
    account_id = fields.Many2one(
        "account.analytic.account",
        string="Project",
    )
    budget_amount = fields.Float(
        string="Budgeted"
    )
    task_id = fields.Many2one(
        "project.task",
        string="Task / Category",
    )

    project_task_line_ids = fields.One2many(
        "budget.project.line",
        "budget_analytic_id",
        string="Project / Task Lines",
    )


    def action_budget_confirm(self):
        """
        عند الضغط على زر Open:
        - نحسب مجموع Budget Cost من budget.project.line
        - نكتبه في budget.line.budget_amount
        """
        for budget in self:
            # 1) مجموع البادجت للمنتجات في تاب Project / Task Lines
            total_products_budget = sum(
                budget.project_task_line_ids.mapped("budget_cost")
            )

            if not budget.budget_line_ids:
                continue

            # 2) نحدد أي سطور Budget Lines نحدّثها
            lines = budget.budget_line_ids
            if budget.account_id:
                # لو في Project محدد على الـ Budget، حدّث السطور اللي لنفس المشروع
                project_lines = lines.filtered(
                    lambda l: l.account_id == budget.account_id
                )
                if project_lines:
                    lines = project_lines

            # 3) نكتب المجموع في Budgeted
            #    (read-only في الفيو لكن قابل للكتابة من الكود)
            lines.write({"budget_amount": total_products_budget})

        # 4) نكمّل السلوك العادي للزرار (تغيير الـ state لـ Open مثلاً)
        return super(BudgetAnalytic, self).action_budget_confirm()


    def _set_name_from_task_category(self):
        """لو الاسم فاضي أو default، خليه اسم الـ Task / Category لأول لاين."""
        for budget in self:
            if budget.name and not budget.name.startswith("e.g."):
                continue

            line = budget.budget_line_ids[:1]
            if line and line.task_id:
                budget.name = line.task_id.name

    @api.model_create_multi
    def create(self, vals_list):
        budgets = super().create(vals_list)
        budgets._set_name_from_task_category()
        return budgets

    def write(self, vals):
        res = super().write(vals)
        if "name" not in vals:
            self._set_name_from_task_category()
        return res

    @api.constrains(
        "project_task_line_ids",
        "project_task_line_ids.budget_cost",
        "budget_line_ids",
        "budget_line_ids.budget_amount",
    )
    def _check_products_budget_core(self):
        for budget in self:
            project_budget = 0.0
            if budget.budget_line_ids:
                project_budget = sum(budget.budget_line_ids.mapped("budget_amount"))

            total_products_budget = sum(
                budget.project_task_line_ids.mapped("budget_cost")
            )

            # 👈 لو البادجت = صفر ما تعملش تشيك خالص
            # (يعني اعتبر إن المرحلة دي مرحلة توزيع أولي من المنتجات)
            if not project_budget:
                continue

            if budget.state == "open" and total_products_budget > project_budget + 0.0001:
                raise ValidationError(_(
                    "Total products budget (%(products).2f) exceeds project budget "
                    "(%(project).2f) for budget '%(budget)s'."
                ) % {
                                          "products": total_products_budget,
                                          "project": project_budget,
                                          "budget": budget.name,
                                      })

    @api.constrains(
        "project_task_line_ids",
        "project_task_line_ids.budget_cost",
        "budget_line_ids",
        "budget_line_ids.budget_amount",
    )
    def _check_products_budget_vs_project_budget(self):
        """
        يشتغل لما تحفظ من شاشة الـ Budget (زي ما هو دلوقتي)
        """
        self._check_products_budget_core()
class BudgetLine(models.Model):
    _inherit = "budget.line"

    def write(self, vals):
        # نفّذ الـ write الأساسي
        res = super().write(vals)

        # لو فيه تعديل على Budgeted وما احناش جوّه sync داخلي
        if "budget_amount" in vals and not self.env.context.get("sync_budget_amount"):
            for line in self:
                # نتأكد إن فيه Budget و Project
                budget = getattr(line, "budget_analytic_id", False)
                project = line.account_id
                if not budget or not project:
                    continue

                # نجيب كل الـ budget.lines التانية:
                # - نفس الـ account_id (المشروع)
                # - ونفس اسم البادجت (S00012 مثلًا)
                siblings = self.search([
                    ("id", "!=", line.id),
                    ("account_id", "=", project.id),
                    ("budget_analytic_id.name", "=", budget.name),
                ])

                if siblings:
                    # نمنع recursion باستخدام context flag
                    siblings.with_context(sync_budget_amount=True).write({
                        "budget_amount": line.budget_amount,
                    })

        return res