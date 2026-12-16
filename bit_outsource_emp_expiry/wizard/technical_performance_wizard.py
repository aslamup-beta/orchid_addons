# -*- coding: utf-8 -*-
from openerp import models, fields, api, exceptions, _


class TechnicalPerformanceWizard(models.TransientModel):
    """Wizard for the 'Technical Team - Performance Report'.
    Collects the date range and the technical engineers (res.users),
    then redirects to the controller that streams the .xlsx file.
    """
    _name = 'technical.performance.wizard'
    _description = 'Technical Team - Performance Report Wizard'

    @api.model
    def _default_date_start(self):
        """First day of the current year (e.g. 2026-01-01)."""
        return fields.Date.context_today(self)[:4] + '-01-01'

    @api.model
    def _get_team_user_ids(self):
        """Team restriction for the logged-in user.

        If the logged-in user is a team leader (job position 185 or 45),
        return the ids of the engineers (job 186/187) of his own team,
        i.e. employees whose manager (parent_id) or coach (coach_id) is
        that leader. Return None when the user is not a team leader
        (= no restriction).
        """
        leader = self.env['hr.employee'].sudo().search(
            [('user_id', '=', self.env.uid)], limit=1)
        if not (leader and leader.job_id.id in (185, 45)):
            return None
        employees = self.env['hr.employee'].sudo().search([
            ('job_id', 'in', [186, 187]),
            ('user_id', '!=', False),
            '|',
            ('parent_id', '=', leader.id),
            ('coach_id', '=', leader.id),
        ])
        return list(set(employees.mapped('user_id').ids))

    @api.model
    def _get_user_domain(self):
        """Domain of the Technical Engineers field (evaluated per user)."""
        team_ids = self._get_team_user_ids()
        if team_ids is None:
            return []
        return [('id', 'in', team_ids)]

    @api.model
    def _default_user_ids(self):
        """Team leaders: their own team. Others: all engineers
        (users of employees with job position 186 or 187)."""
        team_ids = self._get_team_user_ids()
        if team_ids is not None:
            return team_ids
        employees = self.env['hr.employee'].sudo().search([
            ('job_id', 'in', [186, 187]),
            ('user_id', '!=', False),
        ])
        return list(set(employees.mapped('user_id').ids))

    date_start = fields.Date(
        string='Start Date',
        required=True,
        default=_default_date_start,
    )
    date_end = fields.Date(
        string='End Date',
        required=True,
        default=fields.Date.context_today,
    )
    user_ids = fields.Many2many(
        comodel_name='res.users',
        relation='technical_performance_wizard_user_rel',
        column1='wizard_id',
        column2='user_id',
        string='Technical Engineers',
        required=True,
        default=_default_user_ids,
        domain=lambda self: self._get_user_domain(),
    )

    @api.multi
    def _check_dates(self):
        for wizard in self:
            if wizard.date_start and wizard.date_end \
                    and wizard.date_start > wizard.date_end:
                raise exceptions.Warning(
                    _('The start date cannot be later than the end date.')
                )
            if wizard.date_start[:4] != wizard.date_end[:4]:
                raise exceptions.Warning(
                    _('Start Date and End Date must be in the same year.')
                )

    @api.model
    def _get_names(self, field_name, ids):
        """Resolve many2one ids of hr.employee.<field_name> to names
        with ONE query (comodel is read from the field definition, so
        no table name has to be hard-coded)."""
        ids = list(set([i for i in ids if i]))
        if not ids:
            return {}
        comodel = self.env['hr.employee']._fields[field_name].comodel_name
        return dict(self.env[comodel].sudo().browse(ids).name_get())

    @api.multi
    def get_report_data(self):
        """Return the data consumed by the xlsx generator.
        Everything is computed in a single SQL query.
        """
        self.ensure_one()

        selected_ids = set(self.user_ids.ids)
        # Server-side enforcement: team leaders can only report on
        # their own team, whatever was selected in the form.
        team_ids = self._get_team_user_ids()
        if team_ids is not None:
            selected_ids &= set(team_ids)
        user_ids = tuple(selected_ids)
        if not user_ids:
            return {
                'date_start': self._format_date(self.date_start),
                'date_end': self._format_date(self.date_end),
                'year': self.date_end[:4],
                'lines': [],
            }

        report_year = int(self.date_end[:4])
        start_month = int(self.date_start[5:7])
        end_month = int(self.date_end[5:7])

        score_cols = ', '.join(['e.score%d' % i for i in range(1, 13)])
        utl_cols = ', '.join(['e.utl%d' % i for i in range(1, 13)])

        query = """
            SELECT e.id,
                   r.name,
                   e.od_branch_id,
                   e.od_division_id,
                   e.od_joining_date,
                   COALESCE(t.done_count, 0),
                   COALESCE(t.overnight_count, 0),
                   COALESCE(t.out_station_count, 0),
                   %(scores)s,
                   %(utls)s
              FROM hr_employee e
              JOIN resource_resource r ON r.id = e.resource_id
              LEFT JOIN (
                    SELECT pt.user_id,
                           COUNT(*) AS done_count,
                           SUM(CASE WHEN pt.od_overnight = TRUE
                                    THEN 1 ELSE 0 END) AS overnight_count,
                           SUM(CASE WHEN pt.od_outstation = TRUE
                                    THEN 1 ELSE 0 END) AS out_station_count
                      FROM project_task pt
                     WHERE pt.od_stage = 'done'
                       AND pt.date_start >= %%s
                       AND pt.date_start <= %%s
                       AND pt.user_id IN %%s
                  GROUP BY pt.user_id
              ) t ON t.user_id = r.user_id
             WHERE r.user_id IN %%s
          ORDER BY r.name
        """ % {'scores': score_cols, 'utls': utl_cols}

        self.env.cr.execute(query, (
            self.date_start + ' 00:00:00',
            self.date_end + ' 23:59:59',
            user_ids,
            user_ids,
        ))
        rows = self.env.cr.fetchall()

        branch_names = self._get_names(
            'od_branch_id', [r[2] for r in rows])
        division_names = self._get_names(
            'od_division_id', [r[3] for r in rows])

        lines = []
        for row in rows:
            (emp_id, name, branch_id, division_id, joining,
             done, overnight, out_station) = row[:8]
            scores = row[8:20]
            utls = row[20:32]

            # First month counted for this engineer: the report start
            # month, or the joining month if he joined after Start Date.
            first_month = start_month
            if joining and str(joining)[:10] > self.date_start:
                join_year = int(str(joining)[:4])
                if join_year > report_year:
                    first_month = 13  # joined after the report year
                else:
                    first_month = max(first_month, int(str(joining)[5:7]))
            months = end_month - first_month + 1

            if months > 0:
                kpi = sum(float(v or 0.0)
                          for v in scores[first_month - 1:end_month]) / months
                utl = sum(float(v or 0.0)
                          for v in utls[first_month - 1:end_month]) / months
            else:
                kpi = utl = 0.0

            done = int(done or 0)
            overnight = int(overnight or 0)
            out_station = int(out_station or 0)
            lines.append({
                'employee': name or '',
                'branch': branch_names.get(branch_id, ''),
                'division': division_names.get(division_id, ''),
                'kpi': round(kpi, 2),
                'utilization': round(utl, 2),
                'done': done,
                'overnight': overnight,
                'overnight_pct': round(overnight * 100.0 / done, 2)
                if done else 0.0,
                'out_station': out_station,
                'out_station_pct': round(out_station * 100.0 / done, 2)
                if done else 0.0,
            })

        return {
            'date_start': self._format_date(self.date_start),
            'date_end': self._format_date(self.date_end),
            'year': self.date_end[:4],
            'lines': lines,
        }

    @api.model
    def _format_date(self, value):
        if not value:
            return '-'
        try:
            year, month, day = value[:10].split('-')
            return '%s/%s/%s' % (day, month, year)
        except Exception:
            return value

    @api.multi
    def action_generate_report(self):
        self.ensure_one()
        self._check_dates()
        return {
            'type': 'ir.actions.act_url',
            'url': '/technical_performance/xlsx/%s' % self.id,
            'target': 'self',
        }