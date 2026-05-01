from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    is_custody = fields.Boolean(string="Custody")

    custody_line_ids = fields.One2many(
        "purchase.order.custody.line",
        "order_id",
        string="Custody Lines"
    )

    allowed_custody_product_ids = fields.Many2many(
        "product.product",
        compute="_compute_allowed_custody_products",
        store=False
    )

    lock_categ_id = fields.Many2one(
        "product.category",
        string="Locked Product Category",
        compute="_compute_lock_categ_id",
        store=False,
    )

    # =========================
    # ✅ Category check (stop on save + confirm)
    # =========================
    def _check_single_category(self):
        for po in self:
            categs = po.order_line.filtered(
                lambda l: l.product_id and not l.display_type
            ).mapped("product_id.categ_id").filtered(lambda c: c)

            if len(categs) > 1:
                names = ", ".join(sorted(set(categs.mapped("name"))))
                raise UserError(
                    _("You cannot save/confirm this Purchase Order because it contains multiple Product Categories:\n%s")
                    % names
                )

    def button_confirm(self):
        self._check_single_category()
        return super().button_confirm()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._check_single_category()
        records._sync_custody_lines_from_po_lines()
        return records

    def write(self, vals):
        res = super().write(vals)

        # ✅ Prevent infinite recursion
        if self.env.context.get("skip_custody_sync"):
            return res

        self._check_single_category()

        # ✅ Only sync if related fields changed
        if any(k in vals for k in ["order_line", "is_custody"]):
            self._sync_custody_lines_from_po_lines()

        return res

    # =========================
    # ✅ Compute helpers
    # =========================
    @api.depends("order_line.product_id")
    def _compute_lock_categ_id(self):
        for po in self:
            categ = False
            for line in po.order_line:
                if line.product_id and line.product_id.categ_id:
                    categ = line.product_id.categ_id
                    break
            po.lock_categ_id = categ

    @api.depends("order_line.product_id", "order_line.display_type")
    def _compute_allowed_custody_products(self):
        for order in self:
            products = order.order_line.filtered(
                lambda l: not l.display_type and l.product_id
            ).mapped("product_id")
            order.allowed_custody_product_ids = products

    def _get_main_analytic_from_distribution(self, analytic_distribution):
        if not analytic_distribution:
            return False
        analytic_id = max(analytic_distribution.items(), key=lambda x: x[1])[0]
        return int(analytic_id)

    # =========================
    # ✅ Sync custody with PO lines (create/update/delete)
    # =========================
    @api.onchange("is_custody")
    def _onchange_is_custody(self):
        if self.is_custody:
            self._sync_custody_lines_from_po_lines()

    @api.onchange("order_line")
    def _onchange_order_line_sync_custody(self):
        if self.is_custody:
            self._sync_custody_lines_from_po_lines()

    def _sync_custody_lines_from_po_lines(self):
        """
        - Creates custody lines for products in order_line
        - Updates qty/responsible/project
        - Deletes custody lines whose product is removed from PO lines
        """
        for order in self:
            if not order.is_custody:
                continue

            po_lines = order.order_line.filtered(lambda l: l.product_id and not l.display_type)
            po_product_ids = set(po_lines.mapped("product_id").ids)

            existing_lines = order.custody_line_ids.filtered(lambda l: l.product_id)
            existing_map = {l.product_id.id: l for l in existing_lines}

            cmds = []

            # 1) delete custody lines not in PO anymore
            for c_line in existing_lines:
                if c_line.product_id.id not in po_product_ids:
                    cmds.append((2, c_line.id, 0))

            # 2) grouped PO lines (one custody line per product)
            grouped = {}
            for l in po_lines:
                pid = l.product_id.id
                grouped.setdefault(pid, {"qty": 0.0, "line": l})
                grouped[pid]["qty"] += l.product_qty
                grouped[pid]["line"] = l

            for pid, info in grouped.items():
                l = info["line"]
                qty = info["qty"]
                user = l.product_id.categ_id.responsible_user_id
                analytic_id = order._get_main_analytic_from_distribution(l.analytic_distribution)

                vals = {
                    "product_id": pid,
                    "quantity": qty,
                    "responsible_user_id": user.id if user else False,
                    "analytic_account_id": analytic_id,
                }

                if pid in existing_map:
                    cmds.append((1, existing_map[pid].id, vals))
                else:
                    vals.update({"amount": 0.0})
                    cmds.append((0, 0, vals))

            if cmds:
                # ✅ Write with context to prevent recursive write -> sync
                order.with_context(skip_custody_sync=True).write({
                    "custody_line_ids": cmds
                })

    def action_open_vendor_payment(self):
        self.ensure_one()

        if not self.custody_line_ids:
            raise UserError(_("No custody lines found."))

        # ✅ خُد بس السطور اللي لسه متدفعتش
        payable_lines = self.custody_line_ids.filtered(lambda l: l.remaining_amount > 0)

        if not payable_lines:
            raise UserError(_("Nothing remaining to pay."))

        total_amount = sum(payable_lines.mapped("remaining_amount"))

        analytic_id = payable_lines[:1].analytic_account_id.id if payable_lines[:1].analytic_account_id else False

        return {
            "type": "ir.actions.act_window",
            "name": "Vendor Payment",
            "res_model": "account.payment",
            "view_mode": "form",
            "target": "current",
            "context": {
                "default_payment_type": "outbound",
                "default_partner_type": "supplier",
                "default_partner_id": self.partner_id.id if self.partner_id else False,
                "default_amount": total_amount,
                "default_ref": self.name,
                "default_analytic_account_id": analytic_id,
                "default_purchase_order_id": self.id,
            }
        }


class PurchaseOrderCustodyLine(models.Model):
    _name = "purchase.order.custody.line"
    _description = "Purchase Custody Lines"

    order_id = fields.Many2one("purchase.order", required=True, ondelete="cascade")

    product_id = fields.Many2one("product.product", string="Product", required=True)
    quantity = fields.Float(string="Quantity")
    amount = fields.Float(string="Amount")

    responsible_user_id = fields.Many2one("res.users", string="Employee")

    partner_id = fields.Many2one(
        "res.partner",
        string="Vendor",
        compute="_compute_partner_id",
        store=False
    )

    budget_cost = fields.Float(
        string="Budget Cost",
        compute="_compute_budget_cost",
        store=False
    )

    analytic_account_id = fields.Many2one("account.analytic.account", string="Project")

    # ✅ NEW: Tracking payments per custody line
    payment_line_ids = fields.One2many(
        "purchase.custody.payment.line",
        "custody_line_id",
        string="Payments",
    )

    paid_amount = fields.Float(
        string="Paid Amount",
        compute="_compute_paid_amount",
        store=True,
    )

    remaining_amount = fields.Float(
        string="Remaining Amount",
        compute="_compute_remaining_amount",
        store=True,
    )

    @api.depends("responsible_user_id")
    def _compute_partner_id(self):
        for rec in self:
            rec.partner_id = rec.responsible_user_id.partner_id if rec.responsible_user_id else False

    @api.depends("order_id", "product_id")
    def _compute_budget_cost(self):
        for rec in self:
            if not rec.order_id or not rec.product_id:
                rec.budget_cost = 0.0
                continue
            lines = rec.order_id.order_line.filtered(lambda l: l.product_id == rec.product_id)
            rec.budget_cost = sum(lines.mapped("budget_cost")) if lines else 0.0

    # ✅ NEW: compute paid/remaining
    @api.depends("payment_line_ids.amount", "payment_line_ids.payment_id.state")
    def _compute_paid_amount(self):
        for line in self:
            posted_lines = line.payment_line_ids.filtered(
                lambda l: l.payment_id.state in ("posted", "paid")
            )
            line.paid_amount = sum(posted_lines.mapped("amount"))

    @api.depends("amount", "paid_amount")
    def _compute_remaining_amount(self):
        for line in self:
            line.remaining_amount = max(line.amount - line.paid_amount, 0.0)

    # =========================
    # ✅ NEW: Auto fill data when choosing product in "Add a line"
    # =========================
    @api.onchange("product_id")
    def _onchange_product_id_fill_data(self):
        for rec in self:
            if not rec.product_id or not rec.order_id:
                continue

            po_lines = rec.order_id.order_line.filtered(
                lambda l: l.product_id == rec.product_id and not l.display_type
            )

            # Quantity = sum of PO quantities for this product
            rec.quantity = sum(po_lines.mapped("product_qty")) if po_lines else 0.0

            # Employee from product category
            user = rec.product_id.categ_id.responsible_user_id
            rec.responsible_user_id = user.id if user else False

            # Project = main analytic from the last matching PO line (same as your sync logic)
            analytic_id = False
            if po_lines:
                analytic_id = rec.order_id._get_main_analytic_from_distribution(po_lines[-1].analytic_distribution)
            rec.analytic_account_id = analytic_id

    # =========================
    # ✅ UPDATED: Total amount per (product + project) must not exceed budget
    # =========================
    @api.constrains("amount", "product_id", "order_id", "analytic_account_id")
    def _check_amount_not_exceed_budget(self):
        for rec in self:
            if not rec.order_id or not rec.product_id:
                continue

            project = rec.analytic_account_id

            # ✅ نجمع الـ Amount لنفس (Product + Project) عبر كل الـ POs (مش بس نفس الـ PO)
            domain = [
                ("product_id", "=", rec.product_id.id),
                ("analytic_account_id", "=", project.id if project else False),
                ("order_id.is_custody", "=", True),
            ]

            # ✅ اختياري: تجاهل الـ POs الملغية فقط (خلي drafts/confirmed يمشوا)
            # لو حابب تحسب confirmed بس، غيرها لـ ("order_id.state","in",["purchase","done"])
            domain += [("order_id.state", "!=", "cancel")]

            all_lines = self.search(domain)
            total_amount = sum(all_lines.mapped("amount"))

            # ✅ Budget من PO lines (budget_cost) لنفس المنتج + نفس المشروع في الـ PO الحالي
            # (بنفس منطقك main analytic)
            order = rec.order_id
            po_lines = order.order_line.filtered(
                lambda l: l.product_id == rec.product_id and not l.display_type
            )

            budget_lines = po_lines.filtered(lambda l: (
                order._get_main_analytic_from_distribution(l.analytic_distribution) ==
                (project.id if project else False)
            ))
            budget = sum(budget_lines.mapped("budget_cost")) if budget_lines else 0.0

            if total_amount > budget:
                raise ValidationError(
                    _("Total Amount across all Purchase Orders (%s) cannot be greater than Budget Cost (%s) "
                      "for product (%s) in project (%s).")
                    % (
                        total_amount,
                        budget,
                        rec.product_id.display_name,
                        project.display_name if project else _("No Project"),
                    )
                )


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    @api.onchange("order_id")
    def _onchange_order_lock_category_domain(self):
        if self.order_id and self.order_id.lock_categ_id:
            return {"domain": {"product_id": [("categ_id", "=", self.order_id.lock_categ_id.id)]}}
        return {}


class PurchaseCustodyPaymentLine(models.Model):
    _name = "purchase.custody.payment.line"
    _description = "Custody Payment Line"

    payment_id = fields.Many2one("account.payment", required=True, ondelete="cascade")
    custody_line_id = fields.Many2one("purchase.order.custody.line", required=True, ondelete="cascade")
    amount = fields.Float(required=True)

    @api.constrains("amount")
    def _check_amount_positive(self):
        for rec in self:
            if rec.amount <= 0:
                raise ValidationError(_("Amount must be greater than zero."))


class AccountPayment(models.Model):
    _inherit = "account.payment"

    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Project"
    )

    # ✅ NEW: ربط الدفع بالـ PO + allocation lines
    purchase_order_id = fields.Many2one("purchase.order", string="Purchase Order")

    custody_payment_line_ids = fields.One2many(
        "purchase.custody.payment.line",
        "payment_id",
        string="Custody Allocation",
    )

    def action_post(self):
        res = super().action_post()

        for pay in self:
            po = pay.purchase_order_id
            if not po or not po.is_custody:
                continue

            # لو اتعمل allocation قبل كده، متعملش تاني
            if pay.custody_payment_line_ids:
                continue

            remaining_to_allocate = pay.amount
            for cl in po.custody_line_ids.sorted("id"):
                if remaining_to_allocate <= 0:
                    break

                rem = cl.remaining_amount
                if rem <= 0:
                    continue

                alloc = min(rem, remaining_to_allocate)
                self.env["purchase.custody.payment.line"].create({
                    "payment_id": pay.id,
                    "custody_line_id": cl.id,
                    "amount": alloc,
                })
                remaining_to_allocate -= alloc

        return res
