# -*- coding: utf-8 -*-
from openerp import SUPERUSER_ID, api, models


class IrUiMenu(models.Model):
    _inherit = 'ir.ui.menu'

    @api.multi
    @api.returns('self')
    def _filter_visible_menus(self):
        """ Also remove the menus hidden for the current user, together with
            their sub-menus.
        """
        menus = super(IrUiMenu, self)._filter_visible_menus()
        if self.env.uid == SUPERUSER_ID:
            return menus

        # sudo: normal users may not read the hidden_menu_ids field
        hidden = self.env.user.sudo().hidden_menu_ids
        if not hidden:
            return menus

        # 'full_list' skips this filter, which avoids infinite recursion
        all_menus = self.sudo().with_context(**{'ir.ui.menu.full_list': True})
        hidden_ids = set(all_menus.search([('id', 'child_of', hidden.ids)]).ids)
        return menus.filtered(lambda menu: menu.id not in hidden_ids)
