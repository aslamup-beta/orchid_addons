# -*- coding: utf-8 -*-
from openerp import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    # No cache handling is needed here: writing on res.users already clears
    # the menu caches in the base module.
    hidden_menu_ids = fields.Many2many(
        comodel_name='ir.ui.menu',
        relation='beta_hidden_menu_user_rel',
        column1='user_id',
        column2='menu_id',
        string='Hidden Menus',
        help='These menus and all their sub-menus are hidden for this user.')
