# -*- coding: utf-8 -*-
from openerp import models, fields, api
from pprint import pprint
from datetime import datetime
import openerp.addons.decimal_precision as dp
from openerp.exceptions import Warning


class opp_rev_brand_rpt_wiz(models.TransientModel):
    _inherit = 'opp.rev.brand.rpt.wiz'

    @api.multi
    def export_rpt(self):
        if not self.product_brand_ids:
            raise Warning("Please Select Product Brands")

        stage_id = self.stage_id and self.stage_id.id or False
        branch_id = self.branch_id and self.branch_id.id or False

        fm_view = "od_rev_opp_tree_view_1"
        product_brand_ids = [pr.id for pr in self.product_brand_ids]
        #         if product_group_ids:
        #             fm_view = "od_rev_opp_tree_view"
        created_by_ids = [pr.id for pr in self.created_by_ids]
        stage_ids = [pr.id for pr in self.stage_ids]
        branch_ids = [pr.id for pr in self.branch_ids]
        cost_centre_ids = [pr.id for pr in self.cost_centre_ids]
        division_ids = [pr.id for pr in self.division_ids]
        sm_ids = [pr.id for pr in self.sm_ids]
        lead_am_ids = [pr.id for pr in self.lead_am_ids]
        user_id = self.env.user.id
        emp_id = self.env['hr.employee'].search([('user_id', '=', user_id)])
        if emp_id.job_id.id in (40, 83):
            sm_ids = []
            lead_am_ids = [user_id]

        if emp_id.id == 604:
            sm_ids = [pr.id for pr in self.sm_ids]
            lead_am_ids = [pr.id for pr in self.lead_am_ids]

        cust_ids = [pr.id for pr in self.cust_ids]
        owner_ids = [pr.id for pr in self.owner_ids]
        sale_team_ids = [pr.id for pr in self.sale_team_ids]

        date_start = self.date_start
        date_end = self.date_end

        lead_date_start = self.lead_date_start
        lead_date_end = self.lead_date_end
        wiz_id = self.id
        company_id = self.company_id and self.company_id.id
        domain = [('cs_type','!=','internal'),('status', '=', 'active')]
        domain2 = []

        if lead_date_start:
            domain2 += [('create_date', '>=', lead_date_start)]
        if lead_date_end:
            domain2 += [('create_date', '<=', lead_date_end)]

        if domain2:
            lead_data = self.env['crm.lead'].search(domain2)
            lead_ids = [ld.id for ld in lead_data]
            domain += [('lead_id', 'in', lead_ids)]
        if company_id:
            domain += [('company_id', '=', company_id)]
        if created_by_ids:
            domain += [('lead_created_by', 'in', created_by_ids)]
        if stage_ids:
            domain += [('op_stage_id', 'in', stage_ids)]
        if not stage_ids:
            domain += [('op_stage_id', '!=', 6)]
        if branch_ids:
            domain += [('od_branch_id', 'in', branch_ids)]
        if cost_centre_ids:
            domain += [('od_cost_centre_id', 'in', cost_centre_ids)]
        if division_ids:
            domain += [('od_division_id', 'in', division_ids)]

        if sm_ids:
            domain += [('sales_acc_manager', 'in', sm_ids)]

        if lead_am_ids:
            domain += [('lead_acc_manager', 'in', lead_am_ids)]

        if cust_ids:
            domain += [('od_customer_id', 'in', cust_ids)]

        if sale_team_ids:
            domain += [('sale_team_id', 'in', sale_team_ids)]

        if owner_ids:
            domain += [('reviewed_id', 'in', owner_ids)]

        if date_start:
            domain += [('op_expected_booking', '>=', date_start)]
        if date_end:
            domain += [('op_expected_booking', '<=', date_end)]

        cost_sheet_data = self.env['od.cost.sheet'].search(domain)
        result = []
        for sheet in cost_sheet_data:
            sheet_id = sheet.id
            opp_id = sheet.lead_id and sheet.lead_id.id
            opp_create_date = sheet.lead_id and sheet.lead_id.create_date
            date = sheet.approved_date
            expected_booking = sheet.lead_id and sheet.lead_id.date_action
            stage_id = sheet.op_stage_id and sheet.op_stage_id.id
            bdm_user_id = sheet.lead_created_by and sheet.lead_created_by.id
            partner_id = sheet.sudo().od_customer_id and sheet.sudo().od_customer_id.id
            od_class = sheet.sudo().od_customer_id and sheet.sudo().od_customer_id.od_class
            company_id = sheet.company_id and sheet.company_id.id
            branch_id = sheet.od_branch_id and sheet.od_branch_id.id
            sale_team_id = sheet.sale_team_id and sheet.sale_team_id.id
            sam_id = sheet.lead_id and sheet.lead_id.user_id and sheet.lead_id.user_id.id
            lead_am_id = sheet.lead_id and sheet.lead_id.od_lead_user_id and sheet.lead_id.od_lead_user_id.id
            int_note = [pr.name for pr in sheet.lead_id.od_activity_lines1]
            last_up_dte = [pr.date for pr in sheet.lead_id.od_activity_lines1]
            rebate = sheet.prn_ven_reb_cost
            if not int_note:
                int_note = ['-']
            if not last_up_dte:
                last_up_dte = [sheet.write_date]
            if product_brand_ids:
                fm_view = "od_rev_opp_tree_view"
                for line in sheet.mat_brand_weight_line:
                    if line.manufacture_id.id in product_brand_ids:
                        result.append((0, 0, {
                            'wiz_id': wiz_id,
                            'cost_sheet_id': sheet_id,
                            'expected_booking': expected_booking,
                            'opp_id': opp_id,
                            'opp_create_date': opp_create_date,
                            'partner_id': partner_id,
                            'od_class': od_class,
                            'company_id': company_id,
                            'branch_id': branch_id,
                            'sale_team_id': sale_team_id,
                            'bdm_user_id': bdm_user_id,
                            'date': date,
                            'stage_id': stage_id,
                            'product_brand_id': line.manufacture_id and line.manufacture_id.id,
                            'total_sale': line.total_sale,
                            'sale_aftr_disc': line.total_sale_after_disc,
                            'total_cost': line.total_cost,
                            'profit': line.profit,
                            'sam_id': sam_id,
                            'lead_am_id': lead_am_id,
                            'sm_io': int_note[0],
                            'lst_up_dte': last_up_dte[0],
                            'rebate_amnt': rebate
                        }))

        self.wiz_line.unlink()
        self.write({'wiz_line': result})
        #         model_data = self.env['ir.model.data']
        #         tree_view = model_data.get_object_reference( 'orchid_cost_sheet', fm_view)
        return {
            'domain': [('wiz_id', '=', wiz_id)],
            'name': 'Pipeline Brand Report',
            'view_type': 'form',
            'view_mode': 'tree',
            #             'views': [(tree_view and tree_view[1] or False, 'tree')],
            'res_model': 'wiz.rev.brand.rpt.data',
            'type': 'ir.actions.act_window',
        }


class wiz_rev_brand_rpt(models.TransientModel):
    _inherit = 'wiz.rev.brand.rpt.data'

    sale_team_id = fields.Many2one('crm.case.section', string="Sale Team")
