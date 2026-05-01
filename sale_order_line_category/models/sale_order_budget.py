from odoo import models, fields


class SaleOrder(models.Model):
    _inherit = "sale.order"

    def _create_budgets_from_categories(self):
        Budget = self.env["budget.analytic"]
        Task = self.env["project.task"]
        AnalyticAccount = self.env["account.analytic.account"]
        AnalyticPlan = self.env["account.analytic.plan"]

        for order in self:
            categories = order.order_line.mapped("product_id.categ_id").filtered(lambda c: c)
            if not categories:
                continue

            start_date = fields.Date.to_date(order.date_order) if order.date_order else fields.Date.today()
            end_date = start_date

            project = order.project_id
            if not project:
                # اتأكد إنك بتنده _create_project_and_tasks_from_categories قبلها
                continue

            # 1) Analytic Account للمشروع (زي ما كان)
            analytic_name = order.name
            analytic_account = AnalyticAccount.search(
                [
                    ("name", "=", analytic_name),
                    ("company_id", "=", order.company_id.id),
                ],
                limit=1,
            )
            if not analytic_account:
                plan = AnalyticPlan.search([], limit=1)
                if not plan:
                    continue
                analytic_account = AnalyticAccount.create({
                    "name": analytic_name,
                    "company_id": order.company_id.id,
                    "plan_id": plan.id,
                })

            # 2) Budget واحد بس لكل SO (مش لكل Task)
            budget = Budget.search(
                [
                    ("name", "=", order.name),
                    ("company_id", "=", order.company_id.id),
                ],
                limit=1,
            )
            if not budget:
                budget_vals = {
                    "name": order.name,
                    "company_id": order.company_id.id,
                    "user_id": order.user_id.id or self.env.user.id,
                    "budget_type": "expense",
                    "date_from": start_date,
                    "date_to": end_date,
                    # مش شرط نحط task_id هنا؛ هنربط التاسكات في الـ lines
                }
                budget = Budget.create(budget_vals)

            # 3) لفة على الكاتيجوريز عشان نعمل Project/Task Lines
            for categ in categories:
                task = Task.search(
                    [
                        ("project_id", "=", project.id),
                        ("product_categ_id", "=", categ.id),
                    ],
                    limit=1,
                )
                if not task:
                    continue

                BudgetProjectLine = self.env["budget.project.line"]

                products = task.sale_order_line_ids.mapped("product_id")

                for product in products:
                    # نشوف هل فيه سطر موجود لنفس (budget, task, product) ولا لا
                    existing_line = BudgetProjectLine.search([
                        ("budget_analytic_id", "=", budget.id),
                        ("task_id", "=", task.id),
                        ("product_ids", "=", product.id),
                    ], limit=1)

                    if existing_line:
                        # لو موجود خلاص، ما تعملش حاجة
                        continue

                    # لو مش موجود، نعمل السطر الجديد
                    BudgetProjectLine.create({
                        "budget_analytic_id": budget.id,
                        "task_id": task.id,
                        "product_ids": product.id,  # ✅ كده صح لـ Many2one
                    })

            # 4) نتأكد إن فيه Budget Line واحدة للمشروع ده
            existing_line = budget.budget_line_ids.filtered(
                lambda l: l.account_id == analytic_account
            )
            if not existing_line:
                budget.write({
                    "budget_line_ids": [
                        (0, 0, {
                            "account_id": analytic_account.id,
                            # budget_amount هتحطها إنت (1000 مثلاً)
                        })
                    ]
                })


    def action_keep_checked_lines(self):
        """
        زرار Keep Selected Lines:
        - يعمل شغله العادي
        - ينشئ Project & Tasks
        - ينشئ Budgets + Budget Lines
        """
        res = super().action_keep_checked_lines()
        self._create_project_and_tasks_from_categories()
        self._create_budgets_from_categories()
        return res