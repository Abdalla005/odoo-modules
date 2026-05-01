from odoo import models, api

class ProjectProject(models.Model):
    _inherit = 'project.project'

    @api.model
    def create(self, vals):
        project = super().create(vals)

        aa = project.account_id
        if aa:
            # افصل الربط
            project.account_id = False

            # امسحه فقط لو لسه جديد ومفيش عليه lines ومش مربوط بمشاريع تانية
            has_lines = bool(getattr(aa, 'line_ids', False))
            linked_projects = len(getattr(aa, 'project_ids', aa)) if hasattr(aa, 'project_ids') else 1

            if not has_lines and linked_projects <= 1:
                aa.unlink()

        return project

    def write(self, vals):
        if 'account_id' in vals:
            # سيبه في create بس امنعه بعد كده
            if any(self.mapped('account_id')):
                vals.pop('account_id')

        return super().write(vals)