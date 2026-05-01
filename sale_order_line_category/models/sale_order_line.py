from odoo.exceptions import ValidationError
from odoo import _, api, fields, models
from datetime import datetime, time, timedelta


class SaleOrder(models.Model):
    _inherit = "sale.order"

    project_date_start = fields.Date(
        string="Start Date",tracking=1
    )
    project_date_end = fields.Date(
        string="End Date",tracking=1
    )
    total_margin_bug = fields.Monetary(
        string="Total Margin Bug",
        compute="_compute_total_margin_bug",
        store=True,
        currency_field="currency_id",
        readonly=True,tracking=1
    )
    Reference=fields.Char("Reference",tracking=1)


    total_profit_percent = fields.Float(
        string="Total Margin Bug %",
        compute="_compute_total_profit_percent",
        store=True,
        readonly=True,
        tracking=1
    )

    document_ids = fields.Many2many(
        "ir.attachment",
        "sale_order_document_rel",
        "order_id",
        "attachment_id",
        string="Document",
        tracking=1
    )
    rental_order_id = fields.Many2one(
        "rental.order",
        string="Rental Order",
        readonly=True,
        copy=False,
        tracking=1
    )

    @api.constrains("project_date_start", "project_date_end")
    def _check_project_dates_order(self):
        for o in self:
            if o.project_date_start and o.project_date_end and o.project_date_end < o.project_date_start:
                raise ValidationError(_("End Date must be greater than or equal to Start Date."))

    def _sync_rental_datetimes_from_so(self):
        for order in self:
            rental = order.rental_order_id
            if not rental:
                continue

            start_dt = rental.start_datetime
            end_dt = rental.end_datetime

            if order.project_date_start:
                start_dt = datetime.combine(order.project_date_start, time.min)

            # نخليها 12:00 لتفادي timezone shift
            if order.project_date_end:
                end_dt = datetime.combine(order.project_date_end, time(hour=12))

            # ✅ ضمان end > start مهما حصل
            if start_dt and end_dt and end_dt <= start_dt:
                end_dt = start_dt + timedelta(days=1)

            rental.write({
                "start_datetime": start_dt,
                "end_datetime": end_dt,
            })

    def _remove_empty_category_sections(self):
        for order in self:
            lines = order.order_line.sorted("sequence")
            current_section = None
            has_product_under_section = False
            sections_to_remove = self.env["sale.order.line"]

            for line in lines:
                # لو دخلنا على سيكشن جديد
                if line.display_type == "line_section":
                    # قبل ما ننتقل، نشوف السيكشن السابق كان فاضي ولا لا
                    if current_section and not has_product_under_section:
                        sections_to_remove |= current_section

                    # نبدأ سيكشن جديد
                    current_section = line
                    has_product_under_section = False
                    continue

                # لو line product حقيقية
                if not line.display_type and current_section:
                    has_product_under_section = True

            # آخر سيكشن
            if current_section and not has_product_under_section:
                sections_to_remove |= current_section

            # delete
            if sections_to_remove:
                sections_to_remove.unlink()

    def write(self, vals):
        # ✅ 2) بعد الـ Confirm: منع مسح الـ Documents
        if "document_ids" in vals:
            # أي أمر تعديل على many2many (unlink/link/replace/clear) ممنوع بعد sale
            locked_orders = self.filtered(lambda o: o.state in ("sale", "done"))
            if locked_orders:
                raise ValidationError(_("Documents cannot be deleted or modified after confirmation."))

        return super().write(vals)
    @api.depends("order_line.margin_bug", "order_line.display_type")
    def _compute_total_margin_bug(self):
        for order in self:
            lines = order.order_line.filtered(lambda l: not l.display_type)
            order.total_margin_bug = sum(lines.mapped("margin_bug"))

    @api.depends("order_line.price_subtotal", "order_line.budget_cost", "order_line.display_type")
    def _compute_total_profit_percent(self):
        for order in self:
            lines = order.order_line.filtered(lambda l: not l.display_type)
            total_sales = sum(lines.mapped("price_subtotal"))
            total_budget = sum(lines.mapped("budget_cost"))
            total_profit = total_sales - total_budget
            # ⚠️ مهم: نخزنها Ratio (مش *100) علشان widget percentage
            order.total_profit_percent = (total_profit / total_sales) if total_sales else 0.0

    def action_keep_checked_lines(self):
        for order in self:

            # ✅ NEW: لازم يبقى في سطر واحد على الأقل Keep = ON
            kept_lines = order.order_line.filtered(
                lambda l: not l.display_type and getattr(l, "keep_line", False)
            )
            if not kept_lines:
                raise ValidationError(_(
                    "Please select at least one line (Keep = ON) before proceeding."
                ))

            # ✅ (1) Validation عندك زي ما هو
            zero_qty_lines = order.order_line.filtered(
                lambda l: (
                        not l.display_type
                        and getattr(l, "keep_line", False)
                        and (l.product_uom_qty or 0.0) <= 0.0
                )
            )
            if zero_qty_lines:
                products = ", ".join(zero_qty_lines.mapped("product_id.display_name"))
                raise ValidationError(_(
                    "Some selected lines (Keep = ON) have a quantity of 0, so the operation cannot be completed.\n"
                    "Please update the quantity for the following products: %s"
                ) % (products or "—"))

            # ✅ NEW: ممنوع Keep إلا لما كل سطر عليه Keep يكون له Pricing Grace Period
            missing_pricing_date_lines = order.order_line.filtered(
                lambda l: (
                        not l.display_type
                        and getattr(l, "keep_line", False)
                        and not l.pricing_grace_date
                )
            )
            if missing_pricing_date_lines:
                details = "\n".join(
                    "- %s" % (ln.product_id.display_name or ln.name or "—")
                    for ln in missing_pricing_date_lines
                )
                raise ValidationError(_(
                    "Please enter the Pricing Grace Period for the following lines before performing 'Keep Selected Lines':\n%s"
                ) % details)


            # ✅ (3) هنجمع السطور اللي تحت Section = Equipment rentals والـ Keep عليها True
            target_section = "Equipment rentals"
            current_section = None
            selected_lines = []

            def _normalize_section_name(name):
                name = (name or "").strip().lower()
                if "/" in name:
                    name = name.split("/")[-1].strip()
                return name

            for l in order.order_line.sorted(lambda x: (x.sequence, x.id)):
                if l.display_type == "line_section":
                    current_section = (l.name or "").strip()
                    continue

                if not l.display_type:
                    if _normalize_section_name(current_section) == target_section.strip().lower():
                        if getattr(l, "keep_line", False) and l.product_id:
                            selected_lines.append(l)

            # ✅ NEW: لو مفيش سطور مختارة داخل Equipment rentals
            if not selected_lines:
                # مفيش سطور Rental → نكمل عادي بدون إنشاء Rental
                continue
            # ✅ (4) Create Rental Order + Lines
            date_start = fields.Date.context_today(order)
            date_end = date_start

            start_dt = datetime.combine(date_start, time.min)
            end_dt = datetime.combine(date_end, time.max)

            rental_vals = {
                "name": order.name,
                "partner_id": order.partner_id.id,
                "company_id": order.company_id.id,
                "currency_id": order.currency_id.id,
                "start_datetime": start_dt,
                "end_datetime": end_dt,
            }
            # ✅ بعده if
            if order.rental_order_id:
                rental = order.rental_order_id
            else:
                rental = self.env["rental.order"].create(rental_vals)
                order.rental_order_id = rental.id


            existing_products = rental.line_ids.mapped("product_id.id")

            for sl in selected_lines:
                existing_line = rental.line_ids.filtered(
                    lambda l: l.product_id.id == sl.product_id.id
                )

                if existing_line:
                    # ✅ update
                    existing_line.write({
                        "product_uom_qty": sl.product_uom_qty,
                        "price_unit": sl.price_unit,
                    })
                else:
                    # ✅ create
                    rental.write({
                        "line_ids": [(0, 0, {
                            "product_id": sl.product_id.id,
                            "name": sl.name or sl.product_id.display_name,
                            "product_uom_qty": sl.product_uom_qty,
                            "price_unit": sl.price_unit,
                            "tax_id": [(6, 0, sl.tax_id.ids)] if hasattr(sl, "tax_id") else False,
                            "pricing_unit": "day",
                        })]
                    })

            # ✅ اربط الـ SO بالرينتال عشان ما يتكررش
            order.rental_order_id = rental.id

        return super().action_keep_checked_lines()

    def action_confirm(self):
        """
        - يعمل confirm العادي للـ SO
        - يحدّث تواريخ المشروع
        - يحدّث تواريخ الـ Budget Analytic (date_from / date_to)
        - لو validate_analytic: يـ Confirm البادجت لو Draft
        """

        # ✅ NEW: ممنوع Confirm بدون رفع Document واحد على الأقل
        for order in self:
            if not order.document_ids:
                raise ValidationError(_("Please upload at least one document before confirming."))

        for order in self:
            if not order.project_date_start or not order.project_date_end:
                raise ValidationError(_("Please enter the Start Date and End Date before confirming."))
        # ✅ NEW: منع الـ Confirm لو Budget Cost = 0 في أي سطر
        for order in self:
            zero_budget_lines = order.order_line.filtered(
                lambda l: not l.display_type and (l.budget_cost or 0.0) == 0.0
            )
            if zero_budget_lines:
                details = "\n".join("- %s" % (l.product_id.display_name) for l in zero_budget_lines)
                raise ValidationError(_(
                    "Cannot confirm because the Budget Cost is 0 for the following lines:\n%s"
                ) % details)

        # ✅ NEW: منع الـ Confirm لو Employee % = 0 (أو مش موجودة) لأي Category مستخدمة في الـ SO
        for order in self:
            valid_lines = order.order_line.filtered(
                lambda l: not l.display_type and l.product_id and l.product_id.categ_id
            )

            zero_percent_categories = []
            missing_percent_categories = []

            for line in valid_lines:
                category = line.product_id.categ_id

                record = category.so_percentage_ids.filtered(
                    lambda r: r.sale_order_id.id == order.id
                )

                if not record:
                    missing_percent_categories.append(category.display_name or category.name)
                    continue

                if (record[0].employee_percentage or 0.0) == 0.0:
                    zero_percent_categories.append(category.display_name or category.name)

            if missing_percent_categories:
                missing_percent_categories = sorted(set(missing_percent_categories))
                raise ValidationError(_(
                    "Some categories are missing percentage values on this Sales Order, so confirmation cannot be completed:\n%s\n"
                    "Please use 'Add Percentage' to set the required values."
                ) % ("\n".join("- %s" % c for c in missing_percent_categories)))

            if zero_percent_categories:
                zero_percent_categories = sorted(set(zero_percent_categories))
                raise ValidationError(_(
                    "Cannot confirm because the Employee % is 0 for the following categories:\n%s"
                ) % ("\n".join("- %s" % c for c in zero_percent_categories)))

        # ✅ NEW: منع الـ Confirm لو Amount (Subtotal) أقل من Budget Result
        # ✅ NEW: منع الـ Confirm لو Amount (Subtotal) أقل من Budget Result
        for order in self:

            if self.env.context.get("skip_budget_check"):
                continue

            bad_lines = order.order_line.filtered(
                lambda l: not l.display_type and (l.price_subtotal or 0.0) < (l.budget_cost_result or 0.0)
            )

            if bad_lines:

                details = "\n".join(
                    "- %s: Amount=%.2f < Budget Result=%.2f" % (
                        l.product_id.display_name,
                        l.price_subtotal or 0.0,
                        l.budget_cost_result or 0.0
                    )
                    for l in bad_lines
                )

                has_group = self.env.user.has_group(
                    "sale_order_line_category.group_sale_price_override"
                )

                # ❌ مستخدم عادي
                if not has_group:
                    raise ValidationError(_(
                        "Cannot confirm because some lines have an amount less than the Budget Result:\n%s"
                    ) % details)

                # ⚠ مستخدم لديه صلاحية → افتح Wizard
                return {
                    "type": "ir.actions.act_window",
                    "res_model": "sale.budget.warning",
                    "view_mode": "form",
                    "target": "new",
                    "context": {
                        "default_sale_order_id": order.id,
                        "default_message": (
                            f"⚠ Amount أقل من Budget Result:\n\n"
                            f"{details}\n\n"
                            f"هل تريد المتابعة؟"
                        ),
                    },
                }

        # ====== كودك زي ما هو بدون أي تعديل ======
        res = super().action_confirm()

        # ✅ NEW: بعد الـ Confirm اعمل Lock Budget تلقائي على كل Tasks داخل المشروع
        for order in self:
            project = order.project_id
            if project:
                tasks = project.task_ids.filtered(lambda t: not t.is_budget_locked)
                if tasks:
                    tasks.action_lock_budget()

        BudgetAnalytic = self.env["budget.analytic"]

        for order in self:
            # === 1) تحديث البادجت المرتبط بنفس اسم الـ SO ===
            budget = BudgetAnalytic.search([("name", "=", order.name)], limit=1)
            if budget:
                budget_vals = {}
                if order.project_date_start:
                    budget_vals["date_from"] = order.project_date_start
                if order.project_date_end:
                    budget_vals["date_to"] = order.project_date_end
                if budget_vals:
                    budget.write(budget_vals)

                if self.env.context.get("validate_analytic") and getattr(budget, "state", False) == "draft":
                    budget.action_budget_confirm()

            # === 2) تحديث تواريخ المشروع من السيلز أوردر ===
            project = order.project_id
            if project:
                proj_vals = {}
                if order.project_date_start:
                    proj_vals["date_start"] = order.project_date_start
                if order.project_date_end:
                    proj_vals["date"] = order.project_date_end
                if proj_vals:
                    project.write(proj_vals)

        # ============================
        # ✅ NEW: Sync SO Dates -> Rental Datetimes + Confirm Rental
        # ============================
        for order in self:
            rental = getattr(order, "rental_order_id", False)
            if not rental:
                continue

            # 1) Sync dates
            order._sync_rental_datetimes_from_so()

            # 2) Confirm rental automatically when SO is confirmed
            #    (يتعمل Confirm لو Draft فقط)
            if getattr(rental, "state", False) == "draft":
                rental.action_confirm()

        return res

    def _resequence_lines_by_category(self):
        """رتّب سطور الأوردر بحيث:
        - لكل كاتيجوري سيكشن واحد بس (line_section)
        - تحته كل المنتجات اللي تبعه
        """
        SaleLine = self.env["sale.order.line"].with_context(
            skip_categ_resequence=True
        )

        for order in self:
            lines = order.order_line

            product_lines = lines.filtered(
                lambda l: not l.display_type and l.product_categ_id
            )
            if not product_lines:
                continue

            cat_to_lines = {}
            for l in product_lines.sorted("sequence"):
                cat = l.product_categ_id
                cat_to_lines.setdefault(cat, SaleLine.browse())
                cat_to_lines[cat] |= l

            # كل السيكشنات الموجودة حاليًا
            section_lines = lines.filtered(lambda l: l.display_type == "line_section")

            cat_to_section = {}

            for cat, cat_lines in cat_to_lines.items():
                cat_name = cat.display_name or cat.name

                # كل السيكشنات اللي اسمها زي اسم الكاتيجوري
                matching_secs = section_lines.filtered(
                    lambda s, n=cat_name: s.name == n
                )

                if matching_secs:
                    # نخلي أول واحد هو الرسمي
                    sec = matching_secs[0]
                    # والباقي نمسحه عشان مايبقاش في duplications
                    if len(matching_secs) > 1:
                        (matching_secs - sec).unlink()
                else:
                    # مفيش سيكشن للكاتيجوري → نعمل واحد جديد
                    sec = SaleLine.create({
                        "order_id": order.id,
                        "display_type": "line_section",
                        "name": cat_name,
                    })

                cat_to_section[cat] = sec

            # نرتّب الكاتيجوريات حسب أول ظهور لسطورها
            def cat_key(cat):
                seqs = cat_to_lines[cat].mapped("sequence")
                return min(seqs) if seqs else 0

            ordered_cats = sorted(cat_to_lines.keys(), key=cat_key)

            # نعيد بناء sequence من جديد
            new_seq = 10
            for cat in ordered_cats:
                sec = cat_to_section[cat]
                sec.sequence = new_seq
                new_seq += 10

                for l in cat_to_lines[cat].sorted("sequence"):
                    l.sequence = new_seq
                    new_seq += 10


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    # =========================
    # Fields
    # =========================

    budget_cost = fields.Float(
        string="Total Budget Cost",
        compute="_compute_budget_cost",
        store=True,
        readonly=True,
        tracking=1
    )

    product_categ_id = fields.Many2one(
        "product.category",
        string="Product Category",
        related="product_id.categ_id",
        store=True,
        tracking=1
    )

    pricing_grace_date = fields.Date(
        string="Pricing Grace Date",
        help="Deadline for pricing for this category."
        ,tracking=1
    )

    execution_grace_date = fields.Date(
        string="Execution Grace Date",tracking=1,
        help="Deadline for execution for this category."
    )

    budget_cost_result = fields.Float(
        string="Min S Price",
        compute="_compute_budget_cost_result",
        store=True,
        readonly=True,
        tracking=1
    )

    product_uom_qty = fields.Float(default=0 , tracking=1)
    unit = fields.Float(string="Unit budged cost", default=0.0, store=True , tracking=1)

    margin_bug = fields.Monetary(
        string="Margin Bug",
        compute="_compute_margin_bug",
        store=True,
        currency_field="currency_id",
        readonly=True,
        tracking=1
    )

    margin_bug_pct = fields.Float(
        string="Margin Bug %",
        compute="_compute_margin_bug_pct",
        store=True,
        readonly=True,
        tracking=1
    )
    actual_margin = fields.Float(
        string="Actual Margin",
        compute="_compute_margins",
        store=True,
    )

    budget_margin = fields.Float(
        string="Budget Margin",
        compute="_compute_margins",
        store=True,
    )
    delivery_date = fields.Date(
        string="Delivery Date",
        tracking=1
    )
    execution_duration = fields.Float(
        string="Execution Duration",
        tracking=1
    )

    def _sync_delivery_date_to_tasks(self):
        Task = self.env['project.task']

        for order in self:
            project = order.project_id
            if not project:
                continue

            categories = order.order_line.mapped("product_categ_id").filtered(lambda c: c)

            for categ in categories:

                cat_lines = order.order_line.filtered(
                    lambda l: l.product_categ_id == categ
                )

                delivery_date = False

                dates = [d for d in cat_lines.mapped("delivery_date") if d]
                if dates:
                    delivery_date = max(dates)

                if not delivery_date:
                    continue

                task = Task.search([
                    ("project_id", "=", project.id),
                    ("product_categ_id", "=", categ.id),
                ], limit=1)

                if task:
                    task.delivery_date = delivery_date
    @api.depends("price_subtotal", "budget_cost_result")
    def _compute_margins(self):
        for line in self:

            purchased = getattr(line, "purchased_amount", 0.0)

            line.actual_margin = line.price_subtotal - purchased
            line.budget_margin = line.budget_cost_result - purchased

    # =========================
    # Compute Methods
    # =========================

    @api.depends("unit", "product_uom_qty", "duration")
    def _compute_budget_cost(self):
        for line in self:
            line.budget_cost = (
                (line.unit or 0.0)
                * (line.product_uom_qty or 0.0)
                * (line.duration or 1.0)
            )

    @api.depends("price_subtotal", "budget_cost")
    def _compute_margin_bug(self):
        for line in self:
            line.margin_bug = (line.price_subtotal or 0.0) - (line.budget_cost or 0.0)

    @api.depends("price_subtotal", "budget_cost")
    def _compute_margin_bug_pct(self):
        for line in self:
            sale = line.price_subtotal or 0.0
            budget = line.budget_cost or 0.0
            line.margin_bug_pct = ((sale - budget) / sale) if sale else 0.0

    @api.depends(
        "budget_cost",
        "product_id",
        "order_id",
        "product_id.categ_id.so_percentage_ids.employee_percentage",
        "product_id.categ_id.so_percentage_ids.sale_order_id",
    )
    def _compute_budget_cost_result(self):
        for line in self:
            base = line.budget_cost or 0.0

            pct = 0.0
            has_percentage = False

            if line.product_id and line.product_id.categ_id and line.order_id:
                category = line.product_id.categ_id

                record = category.so_percentage_ids.filtered(
                    lambda r: r.sale_order_id.id == line.order_id.id
                )

                if record:
                    has_percentage = True
                    pct = (record[0].employee_percentage or 0.0) / 100.0

            # 🔥 هنا السحر
            if not has_percentage:
                line.budget_cost_result = 0.0
            else:
                line.budget_cost_result = base + (base * pct)

    # =========================
    # Write (Merged Safely)
    # =========================

    def write(self, vals):
        res = super().write(vals)

        # 🔹 Sync pricing_grace_date
        if "pricing_grace_date" in vals and not self.env.context.get("skip_pricing_sync"):
            for line in self:
                if not line.order_id or not line.product_categ_id or not line.pricing_grace_date:
                    continue

                siblings = line.order_id.order_line.filtered(
                    lambda l: l.product_categ_id == line.product_categ_id
                )

                siblings.with_context(skip_pricing_sync=True).write({
                    "pricing_grace_date": line.pricing_grace_date,
                })

        # 🔹 Sync Rental
        sync_keys = {
            "unit",
            "product_uom_qty",
            "price_unit",
            "keep_line",
            "budget_cost_result",
            "budget_cost",
        }

        if sync_keys.intersection(vals.keys()):
            orders = self.mapped("order_id").filtered(lambda o: o)
            for o in orders:
                if hasattr(o, "_sync_rental_from_so"):
                    o._sync_rental_from_so()

        return res

    # =========================
    # Create (Merged Safely)
    # =========================

    @api.model_create_multi
    def create(self, vals_list):

        if self.env.context.get("from_task_category_products"):
            raise ValidationError(_(
                "You cannot create a sales line from here.\n"
                "Please create product lines from the Sales Order screen, "
                "then only update the Budget Cost from the task."
            ))

        lines = super().create(vals_list)

        if not self._context.get("skip_categ_resequence"):
            orders = lines.mapped("order_id")
            orders._resequence_lines_by_category()

        return lines

    # =========================
    # Constraints
    # =========================

    @api.constrains("budget_cost")
    def _check_budget_cost_not_exceed_project_budget(self):
        BudgetAnalytic = self.env["budget.analytic"]
        Task = self.env["project.task"]

        for line in self:
            tasks = Task.search([("sale_order_line_ids", "in", line.id)])
            if not tasks:
                continue

            budgets = BudgetAnalytic.search([
                ("project_task_line_ids.task_id", "in", tasks.ids),
            ])

            if budgets:
                budgets._check_products_budget_core()


class SaleOrderTemplateLine(models.Model):
    _inherit = "sale.order.template.line"

    # override field default
    product_uom_qty = fields.Float(default=0)

    @api.constrains('product_id', 'sale_order_template_id')
    def _check_duplicate_product_in_template(self):
        for line in self:
            if not line.product_id or not line.sale_order_template_id:
                continue

            duplicate = self.search_count([
                ('id', '!=', line.id),
                ('sale_order_template_id', '=', line.sale_order_template_id.id),
                ('product_id', '=', line.product_id.id),
                ('display_type', '=', False)  # عشان يتجاهل section/note
            ])
            if duplicate:
                raise ValidationError(_(
                    "You cannot add the same product more than once within the same Quotation Template."
                ))