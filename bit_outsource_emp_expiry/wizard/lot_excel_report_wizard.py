# -*- coding: utf-8 -*-
import base64
from io import BytesIO
from datetime import datetime

from openerp import models, fields, api
from openerp.exceptions import Warning as UserError

try:
    import openpyxl
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter
except ImportError:
    openpyxl = None


class LotExcelReportWizard(models.TransientModel):
    _name = 'lot.excel.report.wizard'
    _description = 'Serial Number Excel Report Wizard'

    start_date = fields.Date(
        string='Start Date',
        required=True,
        help='Only serial numbers whose expiry date falls on or after '
             'this date will be reported.'
    )
    end_date = fields.Date(
        string='End Date',
        required=True,
        help='Only serial numbers whose expiry date falls on or before '
             'this date will be reported.'
    )
    product_id = fields.Many2one(
        'product.product',
        string='Product',
        help='Only serial numbers linked to this product will be reported. '
             'Leave empty to include all products.'
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Customer',
        help='Only serial numbers linked to this customer will be reported. '
             'Leave empty to include all customers.'
    )

    @api.constrains('start_date', 'end_date')
    def _check_date_range(self):
        for wizard in self:
            if wizard.start_date and wizard.end_date \
                    and wizard.start_date > wizard.end_date:
                raise UserError(
                    'The start date must be earlier than or equal to the '
                    'end date.'
                )

    @api.multi
    def action_generate_report(self):
        """Fetch matching stock.production.lot records and stream them
        into an .xlsx workbook using openpyxl, then return an action that
        downloads the generated file."""
        self.ensure_one()

        if openpyxl is None:
            raise UserError(
                'The "openpyxl" python library is not installed on the '
                'server. Please install it (pip install openpyxl) and '
                'restart Odoo.'
            )

        lot_obj = self.env['stock.production.lot']
        # 'life_date' holds the expiry date of the lot (provided by the
        # 'product_expiry' module). Use a half-open-day range on the
        # datetime string so that lots with a date+time value are still
        # matched correctly against the end date.
        domain = [
            ('life_date', '>=', '%s 00:00:00' % self.start_date),
            ('life_date', '<=', '%s 23:59:59' % self.end_date),
        ]
        if self.product_id:
            domain += [('product_id', '=', self.product_id.id)]
        # NOTE: the customer filter is NOT applied in the domain, because
        # the customer shown in the report comes from the lot's picking
        # (od_customer_id / cost sheet), not from lot.customer_id.

        lots = lot_obj.search(domain, order='name asc')

        # Resolve the origin picking of every lot once (batched)
        picking_by_lot = self._get_lot_picking_map(lots)

        if self.partner_id and lots:
            # Compare on the commercial entity (company), so selecting
            # either the company or one of its contacts matches.
            wanted = self.partner_id.commercial_partner_id
            matching_ids = []
            for lot in lots:
                customer, _project = self._get_customer_project(
                    picking_by_lot.get(lot.id))
                if customer and customer.commercial_partner_id == wanted:
                    matching_ids.append(lot.id)
            lots = lot_obj.browse(matching_ids)

        if not lots:
            raise UserError(
                'No serial numbers were found that expire between %s and '
                '%s for the selected filters.'
                % (self.start_date, self.end_date)
            )

        attachment = self._build_xlsx_attachment(lots, picking_by_lot)

        # '/web/binary/saveas' is the classic Odoo 8 download endpoint: it
        # forces a native "Save As" dialog based on the attachment's
        # 'datas' field and 'datas_fname', which is more reliable across
        # browsers than '/web/content' for triggering an actual download
        # (rather than opening the file inline).
        return {
            'type': 'ir.actions.act_url',
            'url': (
                '/web/binary/saveas?model=ir.attachment&field=datas'
                '&filename_field=datas_fname&id=%s' % attachment.id
            ),
            'target': 'self',
        }

    # ------------------------------------------------------------------
    # Picking lookup
    # ------------------------------------------------------------------
    @api.multi
    def _get_lot_picking_map(self, lots):
        """Return a dict {lot_id: stock.picking record} with the picking in
        which each lot was created (its first done move with a picking).

        Uses two batched SQL queries instead of one lookup per lot:
          1. quants -> move history (done moves, oldest first)
          2. fallback: pack operations (lot entered on a picking that has
             no done quant history yet)
        """
        lot_ids = tuple(lots.ids)
        if not lot_ids:
            return {}
        cr = self.env.cr
        picking_by_lot = {}

        # 1. From quant move history
        cr.execute("""
            SELECT DISTINCT ON (q.lot_id) q.lot_id, m.picking_id
            FROM stock_quant q
            JOIN stock_quant_move_rel r ON r.quant_id = q.id
            JOIN stock_move m ON m.id = r.move_id
            WHERE q.lot_id IN %s
              AND m.picking_id IS NOT NULL
              AND m.state = 'done'
            ORDER BY q.lot_id, m.date, m.id
        """, (lot_ids,))
        for lot_id, picking_id in cr.fetchall():
            picking_by_lot[lot_id] = picking_id

        # 2. Fallback: pack operations for lots not found above
        missing = tuple(set(lot_ids) - set(picking_by_lot))
        if missing:
            cr.execute("""
                SELECT DISTINCT ON (lot_id) lot_id, picking_id
                FROM stock_pack_operation
                WHERE lot_id IN %s
                  AND picking_id IS NOT NULL
                ORDER BY lot_id, id
            """, (missing,))
            for lot_id, picking_id in cr.fetchall():
                picking_by_lot[lot_id] = picking_id

        # Browse all pickings at once (prefetch) and map back to records
        pickings = self.env['stock.picking'].browse(
            list(set(picking_by_lot.values())))
        picking_recs = dict((p.id, p) for p in pickings)
        return dict((lot_id, picking_recs[pid])
                    for lot_id, pid in picking_by_lot.items())

    @api.multi
    def _get_customer_project(self, picking):
        """Return (customer_partner, project_name) for a picking.

        Customer and project are resolved independently:
        - Customer: picking.od_customer_id, falling back to
          picking.od_cost_sheet_id.od_customer_id when it is empty.
        - Project: picking.od_analytic_id, otherwise left empty.
        """
        partner_obj = self.env['res.partner']
        if not picking:
            return partner_obj, ''

        customer = picking.od_customer_id
        if not customer and picking.od_cost_sheet_id:
            customer = picking.od_cost_sheet_id.od_customer_id

        project = picking.od_analytic_id.name or ''
        return customer or partner_obj, project

    @staticmethod
    def _company_name(partner):
        """Show the company name: the partner itself if it is a company,
        otherwise its parent company (falls back to the partner name)."""
        if not partner:
            return ''
        if partner.is_company or not partner.parent_id:
            return partner.name or ''
        return partner.parent_id.name or ''

    # ------------------------------------------------------------------
    # Excel
    # ------------------------------------------------------------------
    @api.multi
    def _build_xlsx_attachment(self, lots, picking_by_lot=None):
        """Builds the workbook, saves it as an ir.attachment and returns
        that attachment record."""
        self.ensure_one()

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Serial Numbers'

        headers = [
            'Customer',
            'Project',
            'Vendor',
            'Start Date',
            'End Date',
            'Part Number',
            'Serial Number',
        ]

        header_font = Font(bold=True, color='FFFFFF', size=11)
        header_fill = PatternFill(start_color='4472C4', end_color='4472C4',
                                   fill_type='solid')
        header_align = Alignment(horizontal='center', vertical='center')
        thin_side = Side(style='thin', color='B7B7B7')
        cell_border = Border(left=thin_side, right=thin_side,
                              top=thin_side, bottom=thin_side)

        last_col = get_column_letter(len(headers))

        # -- Report title --
        ws.merge_cells('A1:%s1' % last_col)
        title_cell = ws['A1']
        title_cell.value = 'Product Subscription Expiration Report'
        title_cell.font = Font(bold=True, size=14, color='1F3864')
        title_cell.alignment = Alignment(horizontal='center',
                                         vertical='center')
        ws.row_dimensions[1].height = 26

        # -- Wizard inputs (report criteria) --
        label_font = Font(bold=True, size=10)
        value_font = Font(size=10)
        criteria = [
            ('Expiry Date From', self._format_date(self.start_date)),
            ('Expiry Date To', self._format_date(self.end_date)),
            ('Product', self.product_id.display_name
                or 'All Products'),
            ('Customer', self.partner_id.display_name
                or 'All Customers'),
            ('Total Serial Numbers', len(lots)),
            ('Generated On', self._now_user_tz()),
        ]
        row_idx = 3
        for label, value in criteria:
            label_cell = ws.cell(row=row_idx, column=1, value=label)
            label_cell.font = label_font
            ws.merge_cells('B%d:%s%d' % (row_idx, last_col, row_idx))
            value_cell = ws.cell(row=row_idx, column=2, value=value)
            value_cell.font = value_font
            value_cell.alignment = Alignment(horizontal='left')
            row_idx += 1

        # one empty row between criteria and the table
        header_row = row_idx + 1

        # -- Table header row --
        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=header_row, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = header_align
            cell.border = cell_border
        ws.row_dimensions[header_row].height = 20

        # -- Picking for every lot (batched), reuse if already computed --
        if picking_by_lot is None:
            picking_by_lot = self._get_lot_picking_map(lots)

        # -- Data rows --
        row_idx = header_row + 1
        for lot in lots:
            picking = picking_by_lot.get(lot.id)
            customer_partner, project = self._get_customer_project(picking)

            customer = self._company_name(customer_partner)
            part_number = lot.product_id.default_code or lot.product_id.name or ''
            vendor = lot.product_id.od_pdt_brand_id.name or ''
            start_date = self._format_date(lot.use_date)
            end_date = self._format_date(lot.life_date)
            serial_number = lot.name or ''

            row_values = [
                customer, project, vendor, start_date,
                end_date, part_number, serial_number,
            ]
            for col_idx, value in enumerate(row_values, start=1):
                cell = ws.cell(row=row_idx, column=col_idx, value=value)
                cell.border = cell_border
                cell.alignment = Alignment(horizontal='left', vertical='center')
            row_idx += 1

        # -- Column widths --
        col_widths = [38, 40, 18, 14, 14, 20, 22]
        for idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = width

        # Keep title, criteria and table header visible while scrolling
        ws.freeze_panes = 'A%d' % (header_row + 1)
        ws.auto_filter.ref = 'A%d:%s%d' % (header_row, last_col,
                                           row_idx - 1)

        # -- Save to memory and create attachment --
        file_stream = BytesIO()
        wb.save(file_stream)
        file_stream.seek(0)
        file_data = base64.b64encode(file_stream.getvalue())

        filename = 'Product Subscription Expiration Report.xlsx'

        attachment = self.env['ir.attachment'].create({
            'name': filename,
            'datas': file_data,
            'datas_fname': filename,
            'mimetype': (
                'application/vnd.openxmlformats-officedocument'
                '.spreadsheetml.sheet'
            ),
            # Deliberately NOT linked to the transient wizard record.
            'res_model': False,
            'res_id': False,
            'type': 'binary',
        })
        return attachment

    @api.multi
    def _now_user_tz(self):
        """Current date/time in the user's timezone, as a string."""
        now = fields.Datetime.context_timestamp(self, datetime.utcnow())
        return now.strftime('%Y-%m-%d %H:%M')

    @staticmethod
    def _format_date(value):
        """stock.production.lot date fields are stored as strings
        ('YYYY-MM-DD' or 'YYYY-MM-DD HH:MM:SS'). Return just the date
        part, or an empty string if not set."""
        if not value:
            return ''
        return value.split(' ')[0]