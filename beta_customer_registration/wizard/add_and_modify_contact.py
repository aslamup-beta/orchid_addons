# -*- coding: utf-8 -*-
from openerp import models, fields, api, _


class WizAddContactPart(models.TransientModel):
    _inherit = 'wiz.add.contact.part'

    def od_get_company_id(self):
        return self.env.user.company_id

    company_id = fields.Many2one('res.company', string='Company', default=od_get_company_id)

    @api.one
    def update_contact(self):
        part_obj = self.env['res.partner']
        for line in self.wiz_line:
            email = line.email
            line.check_email_exists_already(email)
            part_obj.create({'name': line.name,
                             'function': line.function,
                             'contact_dept': line.contact_dept,
                             'phone': line.phone,
                             'mobile': line.mobile,
                             'parent_id': line.partner_id and line.partner_id.id,
                             'email': line.email,
                             'customer': True,
                             'use_parent_address': True,
                             'type': 'contact'})

        return True


class WizAddContactPartLine(models.TransientModel):
    _inherit = 'wiz.add.contact.part.line'

    def od_get_company_id(self):
        return self.env.user.company_id

    company_id = fields.Many2one('res.company', string='Company', default=od_get_company_id)

    contact_dept = fields.Selection([
        ('pro', 'Procurement'),
        ('net', 'Networking'),
        ('cs', 'Cyber Security'),
        ('dc', 'Data Center'),
        ('opr', 'Operation'),
        ('ot', 'OT Security'),
        ('info', 'InfoSec / GRC'),
    ], string='Department', default=False)


class WizModifyContact(models.TransientModel):
    _inherit = 'wiz.modify.contact.part'

    def default_get(self, cr, uid, fields, context=None):
        """
        This function gets default values
        """
        res = super(WizModifyContact, self).default_get(cr, uid, fields, context=context)
        if context is None:
            context = {}
        part = self.pool.get('res.partner')
        parent_id = context and context.get('active_id', False) or False
        contact_ids = part.search(cr, uid, [('parent_id', '=', parent_id)])
        contacts = part.browse(cr, uid, contact_ids)
        vals = []
        for contact in contacts:
            values = {'name': contact.name,
                      'od_active': True,
                      'partner_id': contact.id,
                      'function': contact.function,
                      'contact_dept': contact.contact_dept,
                      'email': contact.email,
                      'mobile': contact.mobile,
                      'phone': contact.phone}
            vals.append(values)
        res['partner_id'] = parent_id
        res['wiz_line'] = [(0, 0, x) for x in vals]
        return res

    @api.one
    def modify_contact(self):
        part_obj = self.env['res.partner']
        for line in self.wiz_line:
            part_rec = part_obj.browse([line.partner_id and line.partner_id.id])
            part_rec.write({'name': line.name,
                            'function': line.function,
                            'contact_dept': line.contact_dept,
                            'email': line.email,
                            'mobile': line.mobile,
                            'phone': line.phone})
        return True


class WizModifyContactLine(models.TransientModel):
    _inherit = 'wiz.modify.contact.part.line'

    def od_get_company_id(self):
        return self.env.user.company_id

    company_id = fields.Many2one('res.company', string='Company', default=od_get_company_id)

    contact_dept = fields.Selection([
        ('pro', 'Procurement'),
        ('net', 'Networking'),
        ('cs', 'Cyber Security'),
        ('dc', 'Data Center'),
        ('opr', 'Operation'),
        ('ot', 'OT Security'),
        ('info', 'InfoSec / GRC'),
    ], string='Department', default=False)


class WizAddContact(models.TransientModel):
    _inherit = 'wiz.add.contact'

    @api.one
    def update_contact(self):
        part_obj = self.env['res.partner']
        for line in self.wiz_line:
            email = line.email
            line.check_email_exists_already(email)
            part_obj.create({'name': line.name,
                             'function': line.function,
                             'contact_dept': line.contact_dept,
                             'phone': line.phone,
                             'mobile': line.mobile,
                             'parent_id': line.partner_id and line.partner_id.id,
                             'email': line.email,
                             'customer': True,
                             'use_parent_address': True,
                             'type': 'contact'})
        return True


class WizAddContactLine(models.TransientModel):
    _inherit = 'wiz.add.contact.line'

    def od_get_company_id(self):
        return self.env.user.company_id

    company_id = fields.Many2one('res.company', string='Company', default=od_get_company_id)

    contact_dept = fields.Selection([
        ('pro', 'Procurement'),
        ('net', 'Networking'),
        ('cs', 'Cyber Security'),
        ('dc', 'Data Center'),
        ('opr', 'Operation'),
        ('ot', 'OT Security'),
        ('info', 'InfoSec / GRC'),
    ], string='Department', default=False)
