# -*- coding: utf-8 -*-
{
    "name": "Beta Customer Registration",
    "version": "8.0.0.0",
    "author": "Nabeel",
    "category": "Sale",
    "description": """ Customer Registration Process""",
    "website": "http://www.betait.net",
    "depends": ['sale', 'orchid_beta', 'beta_customisation'],
    'data': [
        'data/customer_reg_email_template.xml',
        'security/ir.model.access.csv',
        'security/security.xml',
        'views/customer_registration_view.xml',
        'views/res_partner_view.xml',
        'wizard/add_and_modify_contact_view.xml',
    ],
    'demo': [],
    'installable': True,

}
