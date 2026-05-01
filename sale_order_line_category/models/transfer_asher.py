from odoo import models, fields, api


# ==============================
# 1. Extend Asher Location Line
# ==============================
class SaleOrderAsherLocationLine(models.Model):
    _inherit = "sale.order.asher.location.line"

    task_id = fields.Many2one(
        "project.task",
        string="Task",
        ondelete="cascade"
    )

    @api.model
    def create(self, vals):
        record = super().create(vals)

        # 🔥 لما يتعمل line من SO → اربطه بـ Task
        if record.order_id and record.order_id.project_id:
            task = self.env["project.task"].search([
                ("project_id", "=", record.order_id.project_id.id)
            ], limit=1)

            if task:
                record.task_id = task.id

        return record


# ==============================
# 2. Extend Project Task
# ==============================
class ProjectTask(models.Model):
    _inherit = "project.task"

    control_team_line_ids = fields.One2many(
        "sale.order.asher.location.line",
        "task_id",
        string="Control Team"
    )

    @api.onchange("sale_order_id")
    def _onchange_sale_order_id(self):
        """لما تختار SO في التاسك → اربط كل Asher Lines"""
        if self.sale_order_id:
            for line in self.sale_order_id.asher_location_line_ids:
                line.task_id = self.id


# ==============================
# 3. Extend Sale Order (Sync)
# ==============================
class SaleOrder(models.Model):
    _inherit = "sale.order"

    def action_confirm(self):
        res = super().action_confirm()

        for order in self:
            if not order.project_id:
                continue

            task = self.env["project.task"].search([
                ("project_id", "=", order.project_id.id)
            ], limit=1)

            if task:
                for line in order.asher_location_line_ids:
                    line.task_id = task.id

        return res