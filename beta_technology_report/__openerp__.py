# -*- coding: utf-8 -*-
{
    "name": "Beta Technology Report",
    "version": "8.0.0.0",
    "author": "Beta Technology",
    "category": "Sale",
    "description": """ Sale Technology Report""",
    "website": "http://www.betait.net",
    "depends": ['crm', 'beta_customisation', 'orchid_beta'],
    'data': [
        'data/vendor_rebate_email_template.xml',
        'security/ir.model.access.csv',
        'views/costsheet_view.xml',
        'views/vendor_rebate.xml',
        'views/pre_opeation_log_view.xml',
        'views/beta_salaf_view.xml',
        'views/beta_dxb_salaf_mail_template.xml',
        'wizard/sale_in_new_view.xml',
        'wizard/opp_revenue_rpt_new_view.xml',
        'wizard/sale_in_brand_rpt_view.xml',
        'wizard/opp_revenue_brand_rpt_view.xml',
        'wizard/lead_analysis_rpt_new_view.xml',
        'wizard/lost_opp_wiz_rpt_view.xml',
        'wizard/lost_opp_brand_rpt_view.xml',
        'wizard/sale_in_brand_view.xml',
        'wizard/opp_rev_brand_view.xml',
        'wizard/fiscal_rev_rpt_new_view.xml'
    ],
    'demo': [],
    'installable': True,

}
