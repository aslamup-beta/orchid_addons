import datetime
from openerp import models, fields, api, _
from datetime import date
from openerp.exceptions import Warning
from openerp import SUPERUSER_ID
# from dateutil.relativedelta import relativedelta
import openerp.addons.decimal_precision as dp


class od_cost_sheet(models.Model):
    _inherit = 'od.cost.sheet'

    all_brand_weight_line = fields.One2many('od.cost.all.brand.weight', 'cost_sheet_id', string='All Brand Weight',
                                            readonly=True)
    DOMAIN = [('credit', 'Credit'), ('sup', 'Supply'), ('imp', 'Implementation'),
              ('sup_imp', 'Supply & Implementation'), ('cust_trn', 'Customer Training'), ('amc_view', 'AMC View'),
              ('o_m_view', 'O&M View'), ('amc', 'AMC'), ('o_m', 'O&M'), ('poc', '(POC,Presales)'), ('msp', 'MSP')]

    type_of_project_a0 = fields.Selection(DOMAIN, string="Type Of Project A0")
    type_of_project_a1 = fields.Selection(DOMAIN, string="Type Of Project A1")
    type_of_project_a2 = fields.Selection(DOMAIN, string="Type Of Project A2")
    type_of_project_a3 = fields.Selection(DOMAIN, string="Type Of Project A3")
    mat_delivery_notes = fields.Html(string='Material Delivery Notes')
    show_to_customer_mat_delivery_notes = fields.Boolean(string='Show to Customer', default=False)
    show_to_customer_vendor_only = fields.Boolean(string='Vendor Only Display', default=False)
    mat_ren_select_all = fields.Boolean(string="Select All REN")
    cs_type = fields.Selection([('internal', 'Internal'), ('customer', 'Customer')],
                                string="Project Type")

    od_custom_summary_line_ids = fields.One2many(
        'od.cost.sheet.custom.summary.line', 'cost_sheet_id',
        string='Custom Summary Lines', copy=True)
    # Shown on the reports: the VAT rate when every line has the same rate, otherwise 0
    od_custom_summary_tax_percent = fields.Float(
        string='VAT %', digits=(5, 2),
        compute='_compute_od_custom_summary_tax_percent')
    od_custom_summary_untaxed = fields.Float(
        string='Total', digits=(16, 2),
        compute='_compute_od_custom_summary_totals', store=True)
    od_custom_summary_tax = fields.Float(
        string='VAT Amount', digits=(16, 2),
        compute='_compute_od_custom_summary_totals', store=True)
    od_custom_summary_total = fields.Float(
        string='Total After VAT', digits=(16, 2),
        compute='_compute_od_custom_summary_totals', store=True)
    show_cus_summary = fields.Boolean(string='Use this Summary', default=False)

    @api.depends('od_custom_summary_line_ids.price_subtotal',
                 'od_custom_summary_line_ids.price_tax')
    def _compute_od_custom_summary_totals(self):
        for sheet in self:
            lines = sheet.od_custom_summary_line_ids
            untaxed = sum(lines.mapped('price_subtotal'))
            tax = sum(lines.mapped('price_tax'))
            sheet.od_custom_summary_untaxed = untaxed
            sheet.od_custom_summary_tax = tax
            sheet.od_custom_summary_total = untaxed + tax

    # no @api.depends on purpose: computed only when read (reports), never during form edits
    @api.multi
    def _compute_od_custom_summary_tax_percent(self):
        for sheet in self:
            rates = set(sheet.od_custom_summary_line_ids.mapped('tax_percent'))
            sheet.od_custom_summary_tax_percent = rates.pop() if len(rates) == 1 else 0.0

    @api.onchange('mat_ren_select_all')
    def onchange_check_all_mat_ren(self):
        if self.mat_ren_select_all:
            for x in self.mat_main_pro_line:
                x.ren = True
        else:
            for x in self.mat_main_pro_line:
                x.ren = False

    # Override the function to create new Sale In brand report include brands in all tabs
    def get_all_brand_vals(self):
        trn_included = self.included_trn_in_quotation
        mat_incuded = self.included_in_quotation
        ps_incuded = self.included_bim_in_quotation
        is_incuded = self.included_info_sec_in_quotation
        mc_incuded = self.included_bmn_in_quotation
        disc = (abs(self.special_discount) / (self.sum_tot_sale or 1.0)) * 100.0
        res = []
        all_brand_cost = 0.0
        for line in self.mat_main_pro_line:
            if mat_incuded:
                res.append({'manufacture_id': line.manufacture_id and line.manufacture_id.id or False,
                            'total_sale': line.line_price,
                            'total_sale_after_disc': line.line_price * (1 - (disc / 100.0)),
                            'total_cost': line.line_cost_local_currency,
                            'sup_cost': line.discounted_total_supplier_currency,
                            })
                all_brand_cost += line.line_cost_local_currency
        for line in self.trn_customer_training_line:
            if trn_included:
                res.append({'manufacture_id': line.manufacture_id and line.manufacture_id.id or False,
                            'total_sale': line.line_price,
                            'total_sale_after_disc': line.line_price * (1 - (disc / 100.0)),
                            'total_cost': line.line_cost_local_currency,
                            'sup_cost': line.discounted_total_supplier_currency,
                            # 'sup_cost':0.0 Commented by aslam and above line added by aslam because it is manually making zero instead of supplier cost currency
                            })
                all_brand_cost += line.line_cost_local_currency
        for ps_line in self.ps_vendor_line:
            if ps_incuded:
                res.append({'manufacture_id': ps_line.manufacture_id and ps_line.manufacture_id.id or False,
                            'total_sale': ps_line.line_price,
                            'total_sale_after_disc': ps_line.line_price * (1 - (disc / 100.0)),
                            'total_cost': ps_line.line_cost_local_currency,
                            'sup_cost': ps_line.discounted_total_supplier_currency,
                            })
                all_brand_cost += ps_line.line_cost_local_currency
        for is_line in self.info_sec_vendor_line:
            if is_incuded:
                res.append({'manufacture_id': is_line.manufacture_id and is_line.manufacture_id.id or False,
                            'total_sale': is_line.line_price,
                            'total_sale_after_disc': is_line.line_price * (1 - (disc / 100.0)),
                            'total_cost': is_line.line_cost_local_currency,
                            'sup_cost': is_line.discounted_total_supplier_currency,
                            })
                all_brand_cost += is_line.line_cost_local_currency
        for mc_line in self.bmn_spareparts_beta_it_maintenance_line:
            if mc_incuded:
                res.append({'manufacture_id': mc_line.manufacture_id and mc_line.manufacture_id.id or False,
                            'total_sale': mc_line.line_price,
                            'total_sale_after_disc': mc_line.line_price * (1 - (disc / 100.0)),
                            'total_cost': mc_line.line_cost_local_currency,
                            'sup_cost': mc_line.discounted_total_supplier_currency,
                            })
                all_brand_cost += mc_line.line_cost_local_currency
        result = self.grouped_brand_weight(res, all_brand_cost)
        return result

    @api.one
    def generate_all_brand_weight(self):
        vals = self.get_all_brand_vals()
        self.all_brand_weight_line.unlink()
        self.all_brand_weight_line = vals

    @api.one
    def update_cost_sheet(self):
        super(od_cost_sheet, self).update_cost_sheet()
        self.generate_all_brand_weight()

    @api.model
    def default_get(self, fields_list):
        res = super(od_cost_sheet, self).default_get(fields_list)
        tax_id = self.get_default_vat()
        context = self._context
        branch_id = context.get('default_od_branch_id')
        if branch_id == 2:
            tax_id = tax_id
        else:
            tax_id = tax_id.id
        res['tax_id'] = tax_id
        if res.get('costgroup_it_service_line'):
            res['costgroup_it_service_line'].append((0, 0, {
                'name': 'Beta PS Zero Sales',
                'sales_currency_id': self.env.user.company_id.currency_id.id,
                'supplier_currency_id': self.env.user.company_id.currency_id.id,
                'round_up': 1,
                'currency_exchange_factor': 1.0,
                'shipping': 0.0,
                'customs': 0.0,
                'stock_provision': 0.0,
                'conting_provision': 0.500,
                'tax_id': tax_id,
                'customer_discount': 100.0
            }))

        return res

    def print_latest_cost_sheet(self, cr, uid, ids, context=None):
        # self.update_cost_sheet(cr, uid, ids, context=context)
        self.double_check_vat(cr, uid, ids, context=context)
            # self.check_payment_term(cr,uid,ids,context=context)
        return self.pool['report'].get_action(cr, uid, ids, 'report.new_financial_proposal', context=context)


class od_cost_all_brand_weight(models.Model):
    _name = 'od.cost.all.brand.weight'
    _order = "item_int ASC"

    @api.one
    @api.depends('total_sale_after_disc', 'total_cost')
    def _compute_vals(self):
        total_sale = round(self.total_sale_after_disc)
        total_cost = round(self.total_cost)
        profit = total_sale - total_cost
        self.profit = profit
        all_brand_cost = self.all_brand_cost
        if total_sale:
            self.profit_percent = (profit / (total_sale or 1.0)) * 100
        if all_brand_cost:
            self.weight = (total_cost / (all_brand_cost or 1.0)) * 100

    item_int = fields.Integer(string="Item Seq", default=1)
    cost_sheet_id = fields.Many2one('od.cost.sheet', string='Cost Sheet', ondelete='cascade', )
    manufacture_id = fields.Many2one('od.product.brand', string='Brand')
    total_sale = fields.Float(string="Total Brand Sales", digits=dp.get_precision('Account'))
    total_sale_after_disc = fields.Float(string="Total Brand Sales After Discount", digits=dp.get_precision('Account'))
    total_cost = fields.Float(string="Total Brand cost", digits=dp.get_precision('Account'))
    sup_cost = fields.Float(string="Supplier Discounted Price", digits=dp.get_precision('Account'))
    all_brand_cost = fields.Float(string="All Brand Cost", digits=dp.get_precision('Account'))
    profit = fields.Float(string="Profit", compute="_compute_vals", digits=dp.get_precision('Account'))
    profit_percent = fields.Float(string="Profit %", compute="_compute_vals", digits=dp.get_precision('Account'))
    weight = fields.Float(string="Weight", compute="_compute_vals", digits=dp.get_precision('Account'))


class OdCostSectionLine(models.Model):
    _inherit = 'od.cost.section.line'

    hide_section_total = fields.Boolean(string="Hide Section Total", default=False)


class OdCostSheetCustomSummaryLine(models.Model):
    _name = 'od.cost.sheet.custom.summary.line'
    _description = 'Cost Sheet Custom Summary Line'
    _order = 'cost_sheet_id, sequence, id'

    cost_sheet_id = fields.Many2one(
        'od.cost.sheet', string='Cost Sheet',
        required=True, ondelete='cascade', index=True)
    sequence = fields.Integer(default=10)
    uom_id = fields.Many2one('product.uom', string='Unit of Measure')
    name = fields.Text(string='Item', required=True)
    quantity = fields.Float(string='Quantity', digits=(16, 2), default=1.0)
    price_unit = fields.Float(string='Unit Price (SAR)', digits=(16, 2))
    price_subtotal = fields.Float(
        string='Total Price (SAR)', digits=(16, 2),
        compute='_compute_amounts', store=True)
    tax_percent = fields.Float(string='VAT %', digits=(5, 2), default=15.0)
    price_tax = fields.Float(
        string='VAT Amount', digits=(16, 2),
        compute='_compute_amounts', store=True)
    price_total = fields.Float(
        string='Total incl. VAT', digits=(16, 2),
        compute='_compute_amounts', store=True)

    @api.depends('quantity', 'price_unit', 'tax_percent')
    def _compute_amounts(self):
        for line in self:
            subtotal = round(line.quantity * line.price_unit, 2)
            tax = round(subtotal * line.tax_percent / 100.0, 2)
            line.price_subtotal = subtotal
            line.price_tax = tax
            line.price_total = subtotal + tax
