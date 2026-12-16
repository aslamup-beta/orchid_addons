# -*- coding: utf-8 -*-
import io
import re
import urllib

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter

from openerp import http
from openerp.http import request


class TechnicalPerformanceController(http.Controller):
    """Streams the Technical Team - Performance Report as .xlsx."""

    @http.route('/technical_performance/xlsx/<int:wizard_id>',
                type='http', auth='user')
    def download_technical_performance_xlsx(self, wizard_id, **kwargs):
        wizard = request.env['technical.performance.wizard'].browse(
            wizard_id)
        if not wizard.exists():
            return request.not_found()

        data = wizard.get_report_data()
        xlsx_bytes = self._build_workbook(data)

        filename = 'Technical_Team_Performance_Report_%s_to_%s.xlsx' % (
            wizard.date_start, wizard.date_end)
        headers = [
            ('Content-Type',
             'application/vnd.openxmlformats-officedocument'
             '.spreadsheetml.sheet'),
            ('Content-Disposition',
             'attachment; filename="%s"; filename*=UTF-8\'\'%s'
             % (filename, urllib.quote(filename))),
            ('Content-Length', len(xlsx_bytes)),
        ]
        return request.make_response(xlsx_bytes, headers=headers)

    def _build_workbook(self, data):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'Technical Team'

        thin = Side(style='thin', color='000000')
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        title_font = Font(bold=True, size=16)
        label_font = Font(bold=True, size=10)
        header_font = Font(bold=True, size=10, color='FFFFFF')
        header_fill = PatternFill(
            fill_type='solid', start_color='4472C4', end_color='4472C4')
        center = Alignment(horizontal='center', vertical='center',
                           wrap_text=True)
        left = Alignment(horizontal='left', vertical='center')

        # ---- Title ----
        ws.merge_cells('A1:K1')
        ws['A1'] = 'Technical Team - Performance Report'
        ws['A1'].font = title_font
        ws['A1'].alignment = center

        ws['A3'] = 'Period:'
        ws['A3'].font = label_font
        ws['B3'] = '%s to %s' % (data['date_start'], data['date_end'])

        # ---- Table ----
        header_row = 5
        headers = [
            'Sr.', 'Employee', 'Branch', 'Technology Unit',
            'Y2026 KPI', 'Y2026 Utilization', '# of Done Tickets',
            '# of Overnight Tickets', '%', '# of Out Station Tickets', '%',
        ]
        for col_idx, header in enumerate(headers, start=1):
            cell = ws.cell(row=header_row, column=col_idx, value=header)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center
            cell.border = border

        row_idx = header_row + 1
        if data['lines']:
            for sr, line in enumerate(data['lines'], start=1):
                values = [
                    sr,
                    line['employee'],
                    line['branch'],
                    line['division'],
                    line['kpi'],
                    line['utilization'],
                    line['done'],
                    line['overnight'],
                    line['overnight_pct'],
                    line['out_station'],
                    line['out_station_pct'],
                ]
                for col_idx, value in enumerate(values, start=1):
                    cell = ws.cell(row=row_idx, column=col_idx,
                                   value=value)
                    cell.border = border
                    cell.alignment = left if col_idx in (2, 3, 4) \
                        else center
                row_idx += 1
        else:
            ws.merge_cells(start_row=row_idx, start_column=1,
                           end_row=row_idx, end_column=6)
            ws.cell(row=row_idx, column=1,
                    value='No data found for the selected engineers '
                          'and date range.').alignment = center

        widths = [6, 28, 16, 20, 12, 16, 15, 18, 10, 20, 10]
        for col_idx, width in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(col_idx)].width = width
        ws.row_dimensions[header_row].height = 32

        buffer = io.BytesIO()
        wb.save(buffer)
        return buffer.getvalue()
