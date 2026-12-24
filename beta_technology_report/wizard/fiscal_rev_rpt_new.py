# -*- coding: utf-8 -*-
import logging
import time

from openerp import models, fields, api
import openerp.addons.decimal_precision as dp
from openerp.tools.float_utils import float_round

_logger = logging.getLogger(__name__)

# Job positions of project managers: they only see their own projects.
PM_JOB_IDS = (30, 80, 43, 85, 166)

# Columns of fiscal_rev_rpt_data written by the report.
OUT_COLS = [
    'wiz_id', 'cost_sheet_id', 'approved_date', 'partner_id', 'company_id',
    'branch_id', 'project_id', 'analytic_account_id', 'sam_id', 'pm_id',
    'original_sale', 'original_cost', 'original_profit',
    'amended_sale', 'amended_cost', 'amended_profit', 'amended_mp',
    'amended_prof', 'wip', 'collected_amount',
    'actual_sale', 'actual_cost', 'actual_profit', 'actual_mp',
    'date_start', 'date_end', 'closing_date',
    'contract_status', 'contract_start_date', 'contract_end_date',
    'project_type', 'status', 'po_status', 'invoiced_amnt', 'rebate_amnt',
]

# Columns that are floats (NULL in the project table -> 0.0 like the ORM).
FLOAT_COLS = set([
    'original_sale', 'original_cost', 'original_profit', 'amended_sale',
    'amended_cost', 'amended_profit', 'wip', 'actual_sale', 'actual_cost',
    'actual_profit', 'actual_mp', 'rebate_amnt',
])

# report column -> project.project field (same for every kind / level)
COMMON_DIRECT = {
    'sam_id': 'manager_id',
    'partner_id': 'partner_id',
    'company_id': 'company_id',
    'branch_id': 'od_branch_id',
    'cost_sheet_id': 'od_cost_sheet_id',
    'analytic_account_id': 'analytic_account_id',
    'contract_status': 'state',
    'contract_start_date': 'date_start',
    'contract_end_date': 'date',
    'date_end': 'od_analytic_pmo_closing',
}

# 'new' analytic level (od_analytic_level != 'level_old'): same fields for
# AMC and Projects.
NEW_DIRECT = {
    'pm_id': 'od_owner_id',
    'original_sale': 'od_original_sale_price',
    'original_cost': 'od_original_sale_cost',
    'original_profit': 'od_original_sale_profit',
    'amended_sale': 'od_amended_sale_price',
    'amended_cost': 'od_amended_sale_cost',
    'wip': 'od_actual_cost',
    'actual_sale': 'od_actual_sale',
    'actual_cost': 'od_actual_cost',
    'actual_profit': 'od_actual_prof',
    'actual_mp': 'od_timesheet_amount2',
    'rebate_amnt': 'od_rebate',
    'date_start': 'date_start',
    'closing_date': 'od_closing_date',
}

# Computed (non-stored) fields that are replaced by fast SQL / batched code.
COST_INPUTS = set(['analytic_account_id', 'company_id', 'state',
                   'od_manual_cost', 'man_actual_cost'])
SALE_FIELDS = set(['od_amended_profit', 'od_amended_sale_price',
                   'od_amended_sale_cost', 'od_original_sale_price',
                   'od_original_sale_cost', 'od_original_sale_profit',
                   'od_rebate'])
SALE_INPUTS = set(['analytic_account_id', 'parent_id', 'mp_amend',
                   'od_cost_sheet_id', 'od_manual_input',
                   'man_original_sale', 'man_original_cost',
                   'man_amended_sale', 'man_amended_cost', 'man_mp',
                   'check_amend_mp', 'od_check_rebate', 'od_manual_rebate',
                   'od_original_mp'])
TS_INPUTS = set(['analytic_account_id', 'company_id', 'check_actual_mp',
                 'mp_actual'])
AS_INPUTS = set(['analytic_account_id', 'od_manual_input',
                 'man_actual_sale'])
FAST_FIELDS = set(['od_actual_cost', 'od_actual_prof', 'od_actual_sale',
                   'od_timesheet_amount2']) | SALE_FIELDS

# {(database, group): time of the last successful validation against the
# original ORM computation}. Avoids re-running the (slow) ORM check on
# every report run; cleared when the server restarts.
_FAST_OK = {}
FAST_OK_TTL = 24 * 3600
SO_FIELDS = ['od_original_total_price', 'od_original_total_cost',
             'od_amd_total_price', 'od_amd_total_cost']
SOL_FIELDS = ['od_original_line_price', 'od_original_line_cost',
              'price_subtotal', 'od_amended_line_cost']
CS_FIELDS = (['select_a0', 'a_bim_cost', 'a_bmn_cost', 'project_bmn',
              'project_bim', 'no_of_l2_accounts_amc', 'no_of_l2_accounts_om']
             + ['analytic_a%d' % i for i in range(1, 6)]
             + ['tabs_a%d' % i for i in range(1, 4)]
             + ['disc_sales_a%d' % i for i in range(1, 6)]
             + ['cost_a%d' % i for i in range(1, 6)]
             + ['rebate_a%d' % i for i in range(1, 4)])

KINDS = {
    'amc': {
        'types': ('amc', 'o_m'),
        'project_type': 'amc',
        # 'level_old' projects
        'old': {
            'status': 'od_amc_status',
            'owner': 'od_amc_owner_id',
            'pmo': 'od_amc_pmo_closing',
            'close': 'od_amc_closing',
            'start': 'od_amc_start',
            'direct': {
                'pm_id': 'od_amc_owner_id',
                'original_sale': 'od_amc_original_sale',
                'original_cost': 'od_amc_original_cost',
                'original_profit': 'od_amc_original_profit',
                'amended_sale': 'od_amc_amend_sale',
                'amended_cost': 'od_amc_amend_cost',
                # NOTE: same as the old code (profit = amend cost)
                'amended_profit': 'od_amc_amend_cost',
                'wip': 'od_actual_cost',
                'actual_sale': 'od_amc_sale',
                'actual_cost': 'od_amc_cost',
                'actual_profit': 'od_amc_profit',
                'date_start': 'od_amc_start',
                'closing_date': 'od_amc_closing',
            },
        },
    },
    'project': {
        'types': ('credit', 'sup', 'imp', 'sup_imp', 'cust_trn', 'msp'),
        'project_type': 'project',
        'old': {
            'status': 'od_project_status',
            'owner': 'od_project_owner_id',
            'pmo': 'od_project_pmo_closing',
            'close': 'od_project_closing',
            'start': None,
            'direct': {
                'pm_id': 'od_project_owner_id',
                'original_sale': 'od_project_original_sale',
                'original_cost': 'od_project_original_cost',
                'original_profit': 'od_project_original_profit',
                'amended_sale': 'od_project_amend_sale',
                'amended_cost': 'od_project_amend_cost',
                'wip': 'od_project_cost',
                'actual_sale': 'od_project_sale',
                'actual_cost': 'od_project_cost',
                'actual_profit': 'od_project_profit',
                'date_start': 'od_project_start',
                'closing_date': 'od_project_closing',
            },
        },
    },
}


class fiscal_rpt_wiz_new(models.TransientModel):
    _name = 'fiscal.rev.rpt.wiz.new'

    branch_ids = fields.Many2many('od.cost.branch', string="Branch")
    cost_centre_ids = fields.Many2many('od.cost.centre', string="Cost Center")
    division_ids = fields.Many2many('od.cost.division', string="Technology Unit")

    date_start_from = fields.Date(string="Project Planned Starting Date From")
    date_start_to = fields.Date(string="Project Planned Starting Date To")

    date_end_from = fields.Date(string="PMO Expected Closing Date From")
    date_end_to = fields.Date(string="PMO Expected Closing Date To")

    closing_date_from = fields.Date(string="Project Actual Closing  From")
    closing_date_to = fields.Date(string="Project Actual Closing  To")

    partner_ids = fields.Many2many('res.partner', string="Customer")
    pm_ids = fields.Many2many('res.users', 'fisc_proj_wiz_new_pm', 'wiz_id', 'user_id', string="Project Manager")
    sam_ids = fields.Many2many('res.users', 'proj_wiz_new_sam', 'wiz_id', 'user_id', string="Sales Account Manager")
    sale_team_ids = fields.Many2many('crm.case.section', string="Sale Team")
    territory_ids = fields.Many2many('od.partner.territory', string="Territory")
    wiz_line = fields.One2many('fiscal.rev.rpt.data.new', 'wiz_id', string="Wiz Line")
    wip = fields.Boolean(string="Work In Progress")
    closed = fields.Boolean(string="Closed Projects")
    inactive = fields.Boolean(string="Inactive Projects")
    include_invoice = fields.Boolean(string="Include Customer Invoices?", default=True)

    def od_get_company_id(self):
        return self.env.user.company_id
    company_id = fields.Many2one('res.company', string='Company', default=od_get_company_id)

    # ------------------------------------------------------------------
    # Filters / domains (the project list is still found with the ORM
    # search so that record rules, active flag, etc. behave exactly as
    # before - only the slow per-record reading/creating is replaced)
    # ------------------------------------------------------------------
    def _get_filters(self):
        pm_ids = [pr.id for pr in self.pm_ids]
        # For PM default filling their user_id in code
        user_id = self.env.user.id
        emp_id = self.env['hr.employee'].search([('user_id', '=', user_id)])
        if emp_id.job_id.id in PM_JOB_IDS:
            pm_ids = [user_id]
        return {
            'branch_ids': [pr.id for pr in self.branch_ids],
            'cost_centre_ids': [pr.id for pr in self.cost_centre_ids],
            'division_ids': [pr.id for pr in self.division_ids],
            'pm_ids': pm_ids,
            'sam_ids': [pr.id for pr in self.sam_ids],
            'sale_team_ids': [pr.id for pr in self.sale_team_ids],
            'territory_ids': [pr.id for pr in self.territory_ids],
            'partner_ids': [pr.id for pr in self.partner_ids],
            'company_id': self.company_id and self.company_id.id,
        }

    def _build_domain(self, kind, level, flt):
        cfg = KINDS[kind]
        domain = [('od_type_of_project', 'in', cfg['types']),
                  ('state', '!=', 'cancelled'),
                  ('type', '!=', 'view')]
        states = []
        start_f = None
        if level == 'old':
            o = cfg['old']
            domain.append(('od_analytic_level', '=', 'level_old'))
            owner_f, pmo_f, close_f = o['owner'], o['pmo'], o['close']
            status_f, start_f = o['status'], o['start']
            if self.wip:
                states += ['active']
            if self.closed:
                states += ['close']
            if self.inactive:
                states += ['inactive']
        else:
            domain.append(('od_analytic_level', '!=', 'level_old'))
            owner_f, pmo_f, close_f = 'od_owner_id', 'od_analytic_pmo_closing', 'od_closing_date'
            status_f = 'state'
            if self.wip:
                states += ['open', 'pending', 'sign_off']
            if self.closed:
                states += ['close']
            if self.inactive:
                states += ['draft']

        if flt['company_id']:
            domain.append(('company_id', '=', flt['company_id']))
        if flt['partner_ids']:
            domain.append(('partner_id', 'in', flt['partner_ids']))
        if states:
            domain.append((status_f, 'in', states))
        if flt['branch_ids']:
            domain.append(('od_branch_id', 'in', flt['branch_ids']))
        if flt['cost_centre_ids']:
            domain.append(('od_cost_centre_id', 'in', flt['cost_centre_ids']))
        if flt['division_ids']:
            domain.append(('od_division_id', 'in', flt['division_ids']))
        if flt['pm_ids']:
            domain.append((owner_f, 'in', flt['pm_ids']))
        if flt['sam_ids']:
            domain.append(('manager_id', 'in', flt['sam_ids']))
        if flt['sale_team_ids']:
            domain.append(('od_section_id', 'in', flt['sale_team_ids']))
        if flt['territory_ids']:
            domain.append(('od_territory_id', 'in', flt['territory_ids']))

        if start_f:
            if self.date_start_from:
                domain.append((start_f, '>=', self.date_start_from))
            if self.date_start_to:
                domain.append((start_f, '<=', self.date_start_to))
        if self.date_end_from:
            domain.append((pmo_f, '>=', self.date_end_from))
        if self.date_end_to:
            domain.append((pmo_f, '<=', self.date_end_to))
        if self.closing_date_from:
            domain.append((close_f, '>=', self.closing_date_from))
        if self.closing_date_to:
            domain.append((close_f, '<=', self.closing_date_to))
        return domain

    # ------------------------------------------------------------------
    # Fast data fetching
    # ------------------------------------------------------------------
    def _get_columns(self, table):
        self.env.cr.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_name = %s", (table,))
        return set(r[0] for r in self.env.cr.fetchall())

    def _fetch_raw(self, ids, fnames):
        """Return {project_id: {field_name: value}} for the given
        project.project fields using ONE SQL query for every stored field.
        project.project _inherits account.analytic.account, so a field
        lives either in project_project (p) or account_analytic_account (a).
        Non-stored (computed) fields cannot be read with SQL: they are read
        in one batched ORM read (same values as before, just not per
        record).
        """
        values = dict((pid, {}) for pid in ids)
        if not ids:
            return values
        Project = self.env['project.project']
        p_cols = self._get_columns(Project._table)
        a_cols = self._get_columns(self.env['account.analytic.account']._table)

        sql_cols, orm_fields = [], []
        for f in sorted(set(fnames)):
            field = Project._fields.get(f)
            inherited = getattr(field, 'inherited', False)
            if field is None:
                continue
            if not inherited and field.store and f in p_cols:
                sql_cols.append(('p.%s' % f, f))
            elif inherited and f in a_cols:
                sql_cols.append(('a.%s' % f, f))
            else:
                orm_fields.append(f)

        _logger.info('FISCAL REV NEW fetch: %d projects, %d stored fields '
                     '(SQL), %d NON-stored fields (ORM): %s',
                     len(ids), len(sql_cols), len(orm_fields),
                     ', '.join(orm_fields) or '-')
        if sql_cols:
            t0 = time.time()
            query = (
                "SELECT p.id, %s FROM %s p "
                "JOIN %s a ON a.id = p.analytic_account_id "
                "WHERE p.id IN %%s" % (
                    ', '.join(c[0] for c in sql_cols),
                    Project._table,
                    self.env['account.analytic.account']._table))
            self.env.cr.execute(query, (tuple(ids),))
            names = [c[1] for c in sql_cols]
            for row in self.env.cr.fetchall():
                values[row[0]].update(dict(zip(names, row[1:])))
            _logger.info('FISCAL REV NEW fetch: SQL part %.2fs',
                         time.time() - t0)

        # One field at a time so the log shows which computed field is slow.
        for f in orm_fields:
            t0 = time.time()
            for rec in Project.browse(ids).read([f], load='_classic_write'):
                values[rec['id']][f] = rec.get(f)
            _logger.info('FISCAL REV NEW fetch: ORM field %-28s %.2fs',
                         f, time.time() - t0)
        return values

    # ------------------------------------------------------------------
    # Fast replacements for the slow computed fields (od_actual_cost,
    # od_actual_prof and the od_get_total_sale_value group). Every result
    # is validated against the original ORM computation on a small sample;
    # on any difference/error the original ORM computation is used.
    # ------------------------------------------------------------------
    def _fetch_project_values(self, ids, fnames):
        if not ids:
            return {}
        fnames = set(fnames)
        want_cost = bool(fnames & set(['od_actual_cost', 'od_actual_prof']))
        want_sale = bool(fnames & SALE_FIELDS)
        want_ts = 'od_timesheet_amount2' in fnames
        want_as = bool(fnames & set(['od_actual_sale', 'od_actual_prof']))
        raw = fnames - FAST_FIELDS
        if want_as:
            raw |= AS_INPUTS
        if want_ts:
            raw |= TS_INPUTS
        if want_cost:
            raw |= COST_INPUTS
        if want_sale:
            raw |= SALE_INPUTS
        values = self._fetch_raw(ids, raw)

        filled = {}
        if ids and (want_cost or want_sale or want_ts or want_as):
            filled = self._fast_compute(ids, values, want_cost, want_sale,
                                        want_ts, want_as)
        missing = (fnames & FAST_FIELDS) - set(filled)
        if missing:
            _logger.warning('FISCAL REV NEW: slow ORM computation used for: '
                            '%s', ', '.join(sorted(missing)))
            extra = self._fetch_raw(ids, missing)
            for pid in ids:
                values[pid].update(extra[pid])
        for f, vals in filled.items():
            for pid in ids:
                values[pid][f] = vals.get(pid)
        return values

    def _fast_compute(self, ids, values, want_cost, want_sale, want_ts,
                      want_as=False):
        out = {}

        def attempt(label, key, build, extra):
            t0 = time.time()
            group, ok = None, False
            try:
                group = build()
                ok = group is not None and self._validate_fast(
                    ids, values, group, key, extra)
            except Exception:
                _logger.exception('FISCAL REV NEW: fast %s failed, falling '
                                  'back to the ORM', label)
            _logger.info('FISCAL REV NEW fast %s: %s %.2fs', label,
                         'OK' if ok else 'NOT USED', time.time() - t0)
            if ok:
                out.update(group)

        def some(field, n=1):
            return [p for p in ids if values[p].get(field)][:n]

        if want_as:
            attempt('actual sale', 'as',
                    lambda: {'od_actual_sale':
                             self._fast_actual_sale(ids, values)},
                    some('od_manual_input'))
            if 'od_actual_sale' in out:
                for pid in ids:
                    values[pid]['od_actual_sale'] = \
                        out['od_actual_sale'].get(pid)
            elif want_cost:
                # needed by od_actual_prof: original ORM value
                tmp = self._fetch_raw(ids, ['od_actual_sale'])
                for pid in ids:
                    values[pid]['od_actual_sale'] = \
                        tmp[pid].get('od_actual_sale')
        if want_cost:
            def build_cost():
                cost = self._fast_actual_cost(ids, values)
                if cost is None:
                    return None
                return {
                    'od_actual_cost': cost,
                    'od_actual_prof': dict(
                        (pid, (values[pid].get('od_actual_sale') or 0.0)
                         - cost[pid]) for pid in ids),
                }
            attempt('actual cost', 'cost', build_cost,
                    [p for p in ids if values[p].get('state') == 'close'][:1]
                    + some('od_manual_cost'))
        if want_sale:
            attempt('sale values', 'sale',
                    lambda: self._fast_sale_values(ids, values),
                    some('od_manual_input') + some('check_amend_mp')
                    + some('od_check_rebate'))
        if want_ts:
            def build_ts():
                mp = self._fast_timesheet_mp(ids, values)
                return None if mp is None else {'od_timesheet_amount2': mp}
            attempt('timesheet MP', 'ts', build_ts, some('check_actual_mp'))
        return out

    def _pick_sample(self, ids, values, group, extra):
        """A few projects to compare with the original ORM computation:
        the cheapest non-zero ones (the ORM is slow on big projects), one
        zero one, one per company and the special-case projects."""
        def size(pid):
            return sum(abs(group[f].get(pid) or 0.0) for f in group)
        nonzero = sorted([p for p in ids if size(p)], key=size)
        zero = [p for p in ids if not size(p)]
        sample = list(extra) + nonzero[:2] + zero[:1]
        seen = set(values[p].get('company_id') for p in sample)
        for pid in nonzero + zero:
            c = values[pid].get('company_id')
            if c not in seen:
                seen.add(c)
                sample.append(pid)
        out = []
        for pid in sample:
            if pid not in out:
                out.append(pid)
        return out

    def _validate_fast(self, ids, values, group, key, extra=()):
        names = sorted(group)
        # System parameter fiscal_rev_new.validate_fast = False  ->  trust
        # the fast values and skip the (slow) comparison with the original
        # ORM computation. Default (parameter missing): the check runs.
        param = self.env['ir.config_parameter'].sudo().get_param(
            'fiscal_rev_new.validate_fast', 'True')
        if (param or '').strip().lower() in ('false', '0', 'no'):
            _logger.info('FISCAL REV NEW: check of %s skipped (system '
                         'parameter fiscal_rev_new.validate_fast)',
                         ', '.join(names))
            return True
        cache_key = (self.env.cr.dbname, key)
        last = _FAST_OK.get(cache_key)
        if last and time.time() - last < FAST_OK_TTL:
            _logger.info('FISCAL REV NEW: fast values for %s were validated '
                         'earlier (cached, no ORM check)', ', '.join(names))
            return True
        t_val = time.time()
        Project = self.env['project.project']
        sample = self._pick_sample(ids, values, group, extra)
        for pid in sample:
            rec = Project.browse(pid).read(names, load='_classic_write')[0]
            for f in names:
                got = group[f].get(pid) or 0.0
                want = rec.get(f) or 0.0
                if abs(got - want) > max(0.01, abs(want) * 1e-6):
                    _logger.warning(
                        'FISCAL REV NEW: fast value check FAILED for %s on '
                        'project %s: fast=%s original=%s', f, pid, got, want)
                    return False
        _FAST_OK[cache_key] = time.time()
        _logger.info('FISCAL REV NEW: fast values validated for %s on %d '
                     'projects (check %.2fs)', ', '.join(names), len(sample),
                     time.time() - t_val)
        return True

    def _move_state_sql(self):
        """(move line table, SQL expr for od_state, join clause) or None.
        od_state may be a plain column or a related field (move_id.state)
        that is not stored."""
        MoveLine = self.env['account.move.line']
        ml_t = MoveLine._table
        cols = self._get_columns(ml_t)
        missing = set(['analytic_account_id', 'journal_id', 'account_id',
                       'debit', 'credit']) - cols
        if missing:
            _logger.warning('FISCAL REV NEW fast: columns missing in %s: %s',
                            ml_t, ', '.join(sorted(missing)))
            return None
        if 'od_state' in cols:
            return ml_t, 'l.od_state', ''
        fld = MoveLine._fields.get('od_state')
        rel = getattr(fld, 'related', None)
        try:
            link, target = rel
            co_t = self.env[MoveLine._fields[link].comodel_name]._table
            if link not in cols or target not in self._get_columns(co_t):
                return None
            return ml_t, 'mv.%s' % target, \
                'JOIN %s mv ON mv.id = l.%s' % (co_t, link)
        except Exception:
            _logger.warning('FISCAL REV NEW fast: od_state is not a column '
                            'of %s (field=%s related=%s)', ml_t, fld, rel)
            return None

    def _fast_timesheet_mp(self, ids, values):
        """SQL version of the 'actual MP' part of od_get_timesheet_amount()
        -> od_timesheet_amount2 (the unused timesheet search is skipped)."""
        st = self._move_state_sql()
        if st is None:
            return None
        ml_t, state_expr, join = st
        if 'partner_id' not in self._get_columns(ml_t):
            return None
        cr = self.env.cr
        Emp = self.env['hr.employee'].sudo()
        # company -> (WIP accounts, journal), as hard-coded in the original
        config = {6: ([5732], 58), 1: ([2128, 2137], 21)}
        by_company = {}
        for pid in ids:
            by_company.setdefault(values[pid].get('company_id'), []).append(pid)
        result = {}
        for company, pids in by_company.items():
            sums = {}
            if company in config:
                wip, journal = config[company]
                # outsourced engineers (jobs 161/162) are excluded
                emps = Emp.search([
                    '|', ('active', '=', True), ('active', '=', False),
                    ('company_id', '=', company),
                    ('job_id', 'in', (161, 162))])
                partner_ids = [e.address_home_id.id for e in emps]
                params = [x for x in partner_ids if x]
                # same NULL handling as the ORM 'not in' operator
                base = 'l.partner_id NOT IN %s' if params else 'TRUE'
                if len(params) != len(partner_ids):
                    cond = '(%s AND l.partner_id IS NOT NULL)' % base
                else:
                    cond = '(%s OR l.partner_id IS NULL)' % base
                q = ("SELECT l.analytic_account_id, "
                     "SUM(COALESCE(l.debit, 0)) FROM %s l %s "
                     "WHERE l.analytic_account_id IN %%s "
                     "AND l.journal_id = %%s AND l.account_id IN %%s "
                     "AND %s AND %s = 'posted' "
                     "GROUP BY l.analytic_account_id"
                     % (ml_t, join, cond, state_expr))
                aids = tuple(set(values[p].get('analytic_account_id')
                                 for p in pids))
                args = [aids, journal, tuple(wip)]
                if params:
                    args.append(tuple(params))
                cr.execute(q, args)
                sums = dict((r[0], float(r[1] or 0.0)) for r in cr.fetchall())
            for pid in pids:
                v = values[pid]
                mp = sums.get(v.get('analytic_account_id'), 0.0)
                if v.get('check_actual_mp'):
                    mp = v.get('mp_actual') or 0.0
                result[pid] = mp
        return result

    def _fast_actual_cost(self, ids, values):
        """SQL version of _get_cost_from_jv() -> od_actual_cost."""
        Analytic = self.env['account.analytic.account']
        Project = self.env['project.project']
        st = self._move_state_sql()
        if st is None:
            return None
        ml_t, state_expr, join = st

        owners = {}
        for m in ('get_exclude_journal_ids', 'get_wip_account_id',
                  'get_cost_of_sale_account'):
            if hasattr(Analytic, m):
                owners[m] = 'analytic'
            elif hasattr(Project, m):
                owners[m] = 'project'
            else:
                _logger.warning('FISCAL REV NEW fast cost: method %s not '
                                'found on analytic account / project', m)
                return None
        cr = self.env.cr
        by_company = {}
        for pid in ids:
            by_company.setdefault(values[pid].get('company_id'), []).append(pid)

        def sums(aids, accounts, excl=None):
            if not aids or not accounts:
                return {}
            q = ("SELECT l.analytic_account_id, "
                 "SUM(COALESCE(l.debit, 0) - COALESCE(l.credit, 0)) "
                 "FROM %s l %s WHERE l.analytic_account_id IN %%s "
                 "AND %s = 'posted' AND l.account_id IN %%s "
                 % (ml_t, join, state_expr))
            args = [tuple(aids), tuple(accounts)]
            if excl:
                q += "AND l.journal_id NOT IN %s "
                args.append(tuple(excl))
            q += "GROUP BY l.analytic_account_id"
            cr.execute(q, args)
            return dict((r[0], float(r[1] or 0.0)) for r in cr.fetchall())

        result = {}
        for company, pids in by_company.items():
            rep_aid = values[pids[0]].get('analytic_account_id')

            def call(name):
                if owners[name] == 'analytic':
                    rec = Analytic.browse(rep_aid)
                else:
                    rec = Project.browse(pids[0])
                return list(getattr(rec, name)() or [])
            excl = call('get_exclude_journal_ids')
            wip = call('get_wip_account_id')
            cos = call('get_cost_of_sale_account')
            aids = set(values[pid].get('analytic_account_id') for pid in pids)
            wip_sum = sums(aids, wip, excl)
            closed = set(values[pid].get('analytic_account_id')
                         for pid in pids
                         if values[pid].get('state') == 'close')
            cos_sum = sums(closed, cos)
            for pid in pids:
                v = values[pid]
                aid = v.get('analytic_account_id')
                if v.get('state') == 'close':
                    cost = cos_sum.get(aid, 0.0)
                else:
                    cost = wip_sum.get(aid, 0.0)
                if v.get('od_manual_cost'):
                    cost = v.get('man_actual_cost') or 0.0
                result[pid] = cost
        return result

    def _first_orders(self, aids):
        """{analytic id: id of its first non-cancelled sale order} - the
        order the original code gets with search(..., limit=1) using the
        default order of sale.order (date_order desc, id desc)."""
        aids = tuple(set(a for a in aids if a))
        if not aids:
            return {}
        SO = self.env['sale.order']
        if (SO._order or '').replace(' ', '').lower() == 'date_orderdesc,iddesc':
            self.env.cr.execute(
                "SELECT DISTINCT ON (o.project_id) o.project_id, o.id "
                "FROM %s o WHERE o.project_id IN %%s "
                "AND (o.state != 'cancel' OR o.state IS NULL) "
                "ORDER BY o.project_id, o.date_order DESC, o.id DESC"
                % SO._table, (aids,))
            return dict(self.env.cr.fetchall())
        orders = SO.search([('project_id', 'in', list(aids)),
                            ('state', '!=', 'cancel')])
        proj_of = dict((r['id'], r['project_id']) for r in
                       orders.read(['project_id'], load='_classic_write'))
        first = {}
        for oid in orders.ids:
            first.setdefault(proj_of[oid], oid)
        return first

    def _fast_actual_sale(self, ids, values):
        """od_actual_sale = sum of price_subtotal of the lines of the first
        sale order (or of od_sale_line when there is no order), or the
        manual value. price_subtotal (not stored) is rebuilt like
        sale.order.line._amount_line(): round(price * qty) rounded again to
        the currency; lines with price-included taxes use the ORM."""
        env = self.env
        cr = env.cr
        SOL = env['sale.order.line']
        Analytic = env['account.analytic.account']
        aid_of = dict((pid, values[pid].get('analytic_account_id'))
                      for pid in ids)
        aids = list(set(a for a in aid_of.values() if a))
        first = self._first_orders(aids)

        order_sum = {}
        order_ids = tuple(set(first.values()))
        if order_ids:
            precision = env['decimal.precision'].precision_get('Account')
            cr.execute(
                "SELECT l.id, l.order_id, l.price_unit, l.discount, "
                "l.product_uom_qty, c.rounding FROM %s l "
                "JOIN %s o ON o.id = l.order_id "
                "LEFT JOIN %s pl ON pl.id = o.pricelist_id "
                "LEFT JOIN %s c ON c.id = pl.currency_id "
                "WHERE l.order_id IN %%s" % (
                    SOL._table, env['sale.order']._table,
                    env['product.pricelist']._table,
                    env['res.currency']._table), (order_ids,))
            rows = cr.fetchall()
            tax = SOL._fields['tax_id']
            line_ids = tuple(r[0] for r in rows)
            special = set()
            if line_ids:
                cr.execute(
                    "SELECT DISTINCT r.%s FROM %s r JOIN %s t ON t.id = r.%s "
                    "WHERE r.%s IN %%s AND t.price_include = TRUE" % (
                        tax.column1, tax.relation, env['account.tax']._table,
                        tax.column2, tax.column1), (line_ids,))
                special = set(r[0] for r in cr.fetchall())
            for lid, oid, price_unit, discount, qty, rounding in rows:
                if lid in special or not rounding:
                    special.add(lid)
                    continue
                price = (price_unit or 0.0) * (1 - (discount or 0.0) / 100.0)
                total = round(price * (qty or 0.0), precision)
                order_sum[oid] = order_sum.get(oid, 0.0) + float_round(
                    total, precision_rounding=rounding)
            if special:
                order_of = dict((r[0], r[1]) for r in rows)
                for rec in SOL.browse(list(special)).read(
                        ['price_subtotal'], load='_classic_write'):
                    oid = order_of[rec['id']]
                    order_sum[oid] = order_sum.get(oid, 0.0) + (
                        rec.get('price_subtotal') or 0.0)

        # analytic accounts without a sale order: their od_sale_line lines
        nosale_sum = {}
        no_sale = [a for a in aids if a not in first]
        if no_sale and 'od_sale_line' in Analytic._fields:
            comodel = Analytic._fields['od_sale_line'].comodel_name
            lines_of, all_lines = {}, set()
            for r in Analytic.browse(no_sale).read(
                    ['od_sale_line'], load='_classic_write'):
                lines_of[r['id']] = r['od_sale_line'] or []
                all_lines.update(lines_of[r['id']])
            sub = {}
            if all_lines:
                for r in env[comodel].browse(list(all_lines)).read(
                        ['price_subtotal'], load='_classic_write'):
                    sub[r['id']] = r.get('price_subtotal') or 0.0
            for a, ls in lines_of.items():
                nosale_sum[a] = sum(sub[l] for l in ls)

        result = {}
        for pid in ids:
            v = values[pid]
            aid = aid_of[pid]
            if v.get('od_manual_input'):
                val = v.get('man_actual_sale') or 0.0
            elif aid in first:
                val = order_sum.get(first[aid], 0.0)
            else:
                val = nosale_sum.get(aid, 0.0)
            result[pid] = val
        return result

    def _fast_sale_values(self, ids, values):
        """Batched version of od_get_total_sale_value() for the fields the
        report needs: {field: {project_id: value}}."""
        env = self.env
        Analytic = env['account.analytic.account']
        SO = env['sale.order']
        t0 = time.time()
        aid_of = dict((pid, values[pid].get('analytic_account_id'))
                      for pid in ids)
        aids = list(set(a for a in aid_of.values() if a))

        # sale order of every analytic account (first one, default order)
        first = self._first_orders(aids)
        so_vals = {}
        if first:
            for r in SO.browse(list(set(first.values()))).read(
                    SO_FIELDS, load='_classic_write'):
                so_vals[r['id']] = r

        _logger.info('FISCAL REV NEW   sale values: sale orders %.2fs',
                     time.time() - t0)
        t0 = time.time()
        # sale lines for the analytic accounts without a sale order
        no_sale = [a for a in aids if a not in first]
        lines_of, line_vals = {}, {}
        if no_sale:
            field = Analytic._fields.get('od_sale_line')
            if field is None:
                return None
            for r in Analytic.browse(no_sale).read(
                    ['od_sale_line'], load='_classic_write'):
                lines_of[r['id']] = r['od_sale_line'] or []
            all_lines = list(set(l for ls in lines_of.values() for l in ls))
            if all_lines:
                for r in env[field.comodel_name].browse(all_lines).read(
                        SOL_FIELDS, load='_classic_write'):
                    line_vals[r['id']] = r

        _logger.info('FISCAL REV NEW   sale values: sale lines %.2fs',
                     time.time() - t0)
        t0 = time.time()
        # cost sheets
        cs_ids = list(set(values[pid].get('od_cost_sheet_id') for pid in ids
                          if values[pid].get('od_cost_sheet_id')))
        cs_map = {}
        if cs_ids:
            for r in env['od.cost.sheet'].browse(cs_ids).read(
                    CS_FIELDS, load='_classic_write'):
                cs_map[r['id']] = r
        _logger.info('FISCAL REV NEW   sale values: cost sheets %.2fs',
                     time.time() - t0)

        out = dict((f, {}) for f in SALE_FIELDS)
        for pid in ids:
            v = values[pid]
            aid = aid_of[pid]
            parent_id = v.get('parent_id') or False
            mp_amend_manual = v.get('mp_amend') or 0.0
            original_price = original_cost = 0.0
            amended_price = amended_cost = 0.0
            rt_profit = 0.0
            od_rebate = 0.0

            if aid in first:
                so = so_vals[first[aid]]
                original_price = so.get('od_original_total_price') or 0.0
                original_cost = so.get('od_original_total_cost') or 0.0
                amended_price = so.get('od_amd_total_price') or 0.0
                amended_cost = so.get('od_amd_total_cost') or 0.0
            else:
                for lid in lines_of.get(aid, []):
                    ln = line_vals[lid]
                    original_price += ln.get('od_original_line_price') or 0.0
                    original_cost += ln.get('od_original_line_cost') or 0.0
                    amended_price += ln.get('price_subtotal') or 0.0
                    amended_cost += ln.get('od_amended_line_cost') or 0.0

            cs = cs_map.get(v.get('od_cost_sheet_id')) or {}
            f = lambda k: cs.get(k) or 0.0
            if cs and cs.get('select_a0'):
                a = dict((i, cs.get('analytic_a%d' % i) or False)
                         for i in range(1, 6))
                for i in (1, 2, 3):
                    if aid == a[i]:
                        if 3 in (cs.get('tabs_a%d' % i) or []):
                            rt_profit = f('a_bim_cost')
                        amended_price = f('disc_sales_a%d' % i)
                        amended_cost = f('cost_a%d' % i)
                        od_rebate = f('rebate_a%d' % i)
                if parent_id and parent_id == a[4]:
                    no_of_l2 = cs.get('no_of_l2_accounts_amc')
                    if no_of_l2:
                        amended_price = f('disc_sales_a4') / float(no_of_l2)
                        amended_cost = f('cost_a4') / float(no_of_l2)
                        rt_profit = f('a_bmn_cost') / float(no_of_l2)
                if parent_id and parent_id == a[5]:
                    no_of_l2 = cs.get('no_of_l2_accounts_om')
                    if no_of_l2:
                        amended_price = f('disc_sales_a5') / float(no_of_l2)
                        amended_cost = f('cost_a5') / float(no_of_l2)

            if aid == (cs.get('project_bmn') or False):
                rt_profit = f('a_bmn_cost')
            if aid == (cs.get('project_bim') or False):
                rt_profit = f('a_bim_cost')

            if v.get('od_manual_input'):
                original_price = v.get('man_original_sale') or 0.0
                original_cost = v.get('man_original_cost') or 0.0
                amended_price = v.get('man_amended_sale') or 0.0
                amended_cost = v.get('man_amended_cost') or 0.0
                rt_profit = v.get('man_mp') or 0.0
            if v.get('check_amend_mp'):
                rt_profit = mp_amend_manual
            if v.get('od_check_rebate'):
                od_rebate = v.get('od_manual_rebate') or 0.0

            original_profit = original_price - original_cost
            amended_profit = amended_price - amended_cost
            out['od_original_sale_price'][pid] = original_price
            out['od_original_sale_cost'][pid] = original_cost
            out['od_original_sale_profit'][pid] = \
                (v.get('od_original_mp') or 0.0) + original_profit
            out['od_amended_sale_price'][pid] = amended_price
            out['od_amended_sale_cost'][pid] = amended_cost
            out['od_rebate'][pid] = od_rebate
            out['od_amended_profit'][pid] = amended_profit + rt_profit
        return out

    # ------------------------------------------------------------------
    # Invoiced / collected amounts: SQL version of
    # project.project.get_invoice_untaxed_amount() and get_invoice_amt()
    # for ALL projects at once (2 queries instead of ~8 searches per
    # project). Falls back to the original methods if anything does not
    # match (missing columns, or results differing from the originals
    # on a validation sample).
    # ------------------------------------------------------------------
    def _invoice_columns_ok(self):
        inv_cols = self._get_columns(self.env['account.invoice']._table)
        dist_cols = self._get_columns(self.env['od.dist.line']._table)
        need_inv = set(['od_analytic_account', 'type', 'state',
                        'amount_untaxed', 'amount_total', 'residual',
                        'od_refund'])
        need_dist = set(['analytic_id', 'invoice_id', 'value'])
        return need_inv <= inv_cols and need_dist <= dist_cols

    def _aggregate_invoices(self, keys):
        """{analytic id: [refund_untaxed, inv_untaxed, paid_total,
        partial_collected, refund_total, dist_untaxed, dist_paid]}"""
        agg = {}
        keys = tuple(set(k for k in keys if k))
        if not keys:
            return agg
        cr = self.env.cr
        inv_t = self.env['account.invoice']._table
        dist_t = self.env['od.dist.line']._table
        cr.execute("""
            SELECT i.od_analytic_account,
                   SUM(CASE WHEN i.type = 'out_refund'
                             AND i.state NOT IN ('draft', 'cancel')
                            THEN COALESCE(i.amount_untaxed, 0) ELSE 0 END),
                   SUM(CASE WHEN i.type = 'out_invoice'
                             AND i.state NOT IN ('draft', 'cancel')
                            THEN COALESCE(i.amount_untaxed, 0) ELSE 0 END),
                   SUM(CASE WHEN i.type = 'out_invoice'
                             AND i.state IN ('manual', 'paid')
                            THEN COALESCE(i.amount_total, 0) ELSE 0 END),
                   SUM(CASE WHEN i.type = 'out_invoice'
                             AND i.state IN ('accept', 'open')
                            THEN COALESCE(i.amount_total, 0)
                                 - COALESCE(i.residual, 0) ELSE 0 END),
                   SUM(CASE WHEN i.type = 'out_refund'
                             AND i.state NOT IN ('draft', 'cancel')
                            THEN COALESCE(i.amount_total, 0) ELSE 0 END)
              FROM %s i
             WHERE i.od_analytic_account IN %%s
          GROUP BY i.od_analytic_account
        """ % inv_t, (keys,))
        for row in cr.fetchall():
            agg[row[0]] = [float(x or 0.0) for x in row[1:]] + [0.0, 0.0]

        cr.execute("""
            SELECT l.analytic_id,
                   SUM(CASE WHEN i.state NOT IN ('draft', 'cancel')
                            THEN COALESCE(l.value, 0) / 100.0
                                 * COALESCE(i.amount_untaxed, 0)
                            ELSE 0 END),
                   SUM(CASE WHEN i.state = 'paid'
                            THEN COALESCE(l.value, 0) / 100.0
                                 * COALESCE(i.amount_untaxed, 0)
                            ELSE 0 END)
              FROM %s l
              JOIN %s i ON i.id = l.invoice_id
             WHERE l.analytic_id IN %%s
               AND COALESCE(i.od_refund, FALSE) = FALSE
          GROUP BY l.analytic_id
        """ % (dist_t, inv_t), (keys,))
        for row in cr.fetchall():
            a = agg.setdefault(row[0], [0.0] * 7)
            a[5] = float(row[1] or 0.0)
            a[6] = float(row[2] or 0.0)
        return agg

    def _invoice_formula(self, a, v):
        """Same arithmetic as the two original methods.
        a = aggregates (or None), v = project values."""
        a = a or [0.0] * 7
        refund_untaxed, inv_untaxed, paid_total, partial, refund_total, \
            dist_untaxed, dist_paid = a
        # get_invoice_untaxed_amount()
        if v.get('od_manual_invoice'):
            invoiced = v.get('od_manual_invoice_amnt') or 0.0
        else:
            invoiced = (inv_untaxed + dist_untaxed) - refund_untaxed
        # get_invoice_amt()
        if v.get('od_pmo_collected'):
            collected = v.get('od_collected') or 0.0
        else:
            collected = (paid_total + partial - refund_total) / 1.05
            if abs(collected) < 1:
                collected = 0.0
            collected += dist_paid
        return invoiced, collected

    def _get_invoice_map(self, ids, values):
        """{project_id: (invoiced, collected)} or None -> use originals."""
        if not ids:
            return {}
        if not self._invoice_columns_ok():
            _logger.warning('FISCAL REV NEW: invoice columns not found, '
                            'using the original invoice methods (slow).')
            return None
        Project = self.env['project.project']
        # The originals search invoices with od_analytic_account = self.id
        # (project id). Try that first, then the analytic account id.
        for mode in ('id', 'analytic'):
            if mode == 'id':
                keymap = dict((pid, pid) for pid in ids)
            else:
                keymap = dict((pid, values[pid].get('analytic_account_id'))
                              for pid in ids)
            agg = self._aggregate_invoices(keymap.values())
            result = dict(
                (pid, self._invoice_formula(agg.get(keymap[pid]), values[pid]))
                for pid in ids)
            sample = list(ids[:3])
            sample += [pid for pid in ids
                       if pid not in sample and result[pid] != (0.0, 0.0)][:5]
            ok = True
            for pid in sample:
                proj = Project.browse(pid)
                exp = (proj.get_invoice_untaxed_amount() or 0.0,
                       proj.get_invoice_amt() or 0.0)
                for got, want in zip(result[pid], exp):
                    if abs(got - want) > max(0.01, abs(want) * 1e-6):
                        ok = False
                        _logger.warning(
                            'FISCAL REV NEW: invoice check failed (key=%s) '
                            'project %s: sql=%s original=%s',
                            mode, pid, result[pid], exp)
                        break
                if not ok:
                    break
            if ok:
                _logger.info('FISCAL REV NEW: invoice SQL validated '
                             '(key=%s, %d samples)', mode, len(sample))
                return result
        _logger.warning('FISCAL REV NEW: invoice SQL did not match the '
                        'original methods, using them (slow).')
        return None

    def _make_rows(self, kind, level, ids, include_invoice):
        cfg = KINDS[kind]
        direct = dict(COMMON_DIRECT)
        if level == 'old':
            direct.update(cfg['old']['direct'])
            status_f = cfg['old']['status']
        else:
            direct.update(NEW_DIRECT)
            status_f = 'state'

        need = set(direct.values())
        need.add(status_f)
        need.add('od_rebate')
        if include_invoice:
            need.update(['od_manual_invoice', 'od_manual_invoice_amnt',
                         'od_pmo_collected', 'od_collected'])
        if level == 'new':
            need.add('od_amended_profit')
        elif kind == 'project':
            need.add('od_project_amend_profit')

        t_fetch = time.time()
        values = self._fetch_project_values(ids, need)
        t_fetch = time.time() - t_fetch
        t_invoice = time.time()
        inv_map = self._get_invoice_map(ids, values) if include_invoice \
            else None
        t_invoice = time.time() - t_invoice

        # cost sheet data: one batched read
        cs_ids = list(set(v.get('od_cost_sheet_id') for v in values.values()
                          if v.get('od_cost_sheet_id')))
        cs_vals = {}
        t_cs = time.time()
        if cs_ids:
            for rec in self.env['od.cost.sheet'].browse(cs_ids).read(
                    ['approved_date', 'po_status'], load='_classic_write'):
                cs_vals[rec['id']] = rec
            _logger.info('FISCAL REV NEW cost sheet read: %d sheets %.2fs',
                         len(cs_ids), time.time() - t_cs)

        Project = self.env['project.project']
        rows = []
        for pid in ids:
            r = values.get(pid, {})
            row = {
                'wiz_id': self.id,
                'project_id': pid,
                'project_type': cfg['project_type'],
            }
            for out_col, f in direct.items():
                v = r.get(f)
                row[out_col] = (v or 0.0) if out_col in FLOAT_COLS else (v or None)

            cs = cs_vals.get(r.get('od_cost_sheet_id'), {})
            row['approved_date'] = cs.get('approved_date') or None
            row['po_status'] = cs.get('po_status') or None

            st = r.get(status_f)
            if level == 'old':
                if st == 'active':
                    row['status'] = 'Open'
                elif st == 'close':
                    row['status'] = 'Closed'
                else:
                    row['status'] = 'Inactive'
                row['amended_mp'] = 0.0
                row['actual_mp'] = 0.0
                row['rebate_amnt'] = 0.0
                if kind == 'project':
                    prof = (r.get('od_project_amend_profit') or 0.0) + \
                        (r.get('od_rebate') or 0.0)
                    row['amended_profit'] = prof
                    row['amended_prof'] = prof
                # The old code always computed the invoice amounts; they
                # are only shown when 'Include Customer Invoices?' is on.
                need_invoice = include_invoice
            else:
                if st in ('open', 'pending', 'sign_off'):
                    row['status'] = 'Open'
                elif st == 'close':
                    row['status'] = 'Closed'
                else:
                    row['status'] = 'Inactive'
                profit = row['amended_sale'] - row['amended_cost']
                rebate = r.get('od_rebate') or 0.0
                amended_profit = r.get('od_amended_profit') or 0.0
                row['amended_profit'] = amended_profit + rebate
                row['amended_prof'] = profit + rebate
                row['amended_mp'] = amended_profit - profit
                need_invoice = include_invoice

            if need_invoice:
                if inv_map is not None:
                    row['invoiced_amnt'], row['collected_amount'] = \
                        inv_map[pid]
                else:
                    t0 = time.time()
                    proj = Project.browse(pid)
                    row['invoiced_amnt'] = proj.get_invoice_untaxed_amount()
                    row['collected_amount'] = proj.get_invoice_amt()
                    t_invoice += time.time() - t0
            rows.append(row)
        _logger.info(
            'FISCAL REV NEW %s/%s: %d projects, sql/orm fetch %.2fs, '
            'invoice methods %.2fs', kind, level, len(ids), t_fetch,
            t_invoice)
        return rows

    def _get_rows(self, kind):
        flt = self._get_filters()
        Project = self.env['project.project']
        rows = []
        for level in ('old', 'new'):
            t0 = time.time()
            ids = Project.search(self._build_domain(kind, level, flt)).ids
            _logger.info('FISCAL REV NEW %s/%s: search %.2fs',
                         kind, level, time.time() - t0)
            rows += self._make_rows(kind, level, ids, self.include_invoice)
        return rows

    def get_project_vals(self):
        return self._get_rows('project')

    def get_amc_vals(self):
        return self._get_rows('amc')

    def _insert_rows(self, rows):
        """Bulk insert straight into the transient table (multi-row
        INSERT) instead of creating one ORM record per line."""
        if not rows:
            return
        cr = self.env.cr
        uid = self.env.uid
        table = self.env['fiscal.rev.rpt.data.new']._table
        head = "INSERT INTO %s (id, create_uid, create_date, write_uid, " \
               "write_date, %s) VALUES " % (table, ', '.join(OUT_COLS))
        tmpl = "(nextval('%s_id_seq'), %%s, (now() at time zone 'UTC'), %%s, " \
               "(now() at time zone 'UTC'), %s)" % (
                   table, ', '.join(['%s'] * len(OUT_COLS)))
        step = 500
        for i in range(0, len(rows), step):
            args = ','.join(
                cr.mogrify(tmpl, [uid, uid] + [r.get(c) for c in OUT_COLS])
                for r in rows[i:i + step])
            cr.execute(head + args)

    @api.multi
    def export_rpt(self):
        self.ensure_one()
        t_all = time.time()
        rows = self.get_project_vals() + self.get_amc_vals()
        t_rows = time.time() - t_all

        table = self.env['fiscal.rev.rpt.data.new']._table
        self.env.cr.execute("DELETE FROM %s WHERE wiz_id = %%s" % table, (self.id,))
        t0 = time.time()
        self._insert_rows(rows)
        _logger.info('FISCAL REV NEW: build rows %.2fs, insert %d rows %.2fs',
                     t_rows, len(rows), time.time() - t0)
        del rows
        self.env['fiscal.rev.rpt.data.new'].invalidate_cache()
        self.invalidate_cache()

        model_data = self.env['ir.model.data']

        vw = 'no_inv_od_fiscal_rev_data_tree_view_new'
        closed = self.closed
        if closed:
            vw = 'no_inv_od_fiscal_rev_data_closed_tree_view_new'

        if self.include_invoice:
            vw = 'od_fiscal_rev_data_tree_view_new'
            closed = self.closed
            if closed:
                vw = 'od_fiscal_rev_data_closed_tree_view_new'
        tree_view = model_data.get_object_reference('beta_technology_report', vw)

        return {
            'domain': [('wiz_id', '=', self.id)],
            'name': 'Revenue Report',
            'view_type': 'form',
            'view_mode': 'tree',
            'views': [(tree_view and tree_view[1] or False, 'tree')],
            'context': {'search_default_status': 1},
            'res_model': 'fiscal.rev.rpt.data.new',
            'type': 'ir.actions.act_window',
        }


class fiscal_rev_rpt_data_new(models.TransientModel):
    _name = 'fiscal.rev.rpt.data.new'
    wiz_id = fields.Many2one('fiscal.rev.rpt.wiz.new', string="Wizard")
    cost_sheet_id = fields.Many2one('od.cost.sheet', string='Cost Sheet')
    approved_date = fields.Date(string="Approved Date")
    partner_id = fields.Many2one('res.partner', string="Customer")
    company_id = fields.Many2one('res.company', string="Company")
    branch_id = fields.Many2one('od.cost.branch', string="Branch")
    project_id = fields.Many2one('project.project', string='Project')
    analytic_account_id = fields.Many2one('account.analytic.account', string='Analytic Account')
    sam_id = fields.Many2one('res.users', string="Sale Account Manager")
    pm_id = fields.Many2one('res.users', string="Project Manager")
    original_sale = fields.Float(string="Original Sale", digits=dp.get_precision('Account'))
    original_cost = fields.Float(string="Original Cost", digits=dp.get_precision('Account'))
    original_profit = fields.Float(string="Original Profit", digits=dp.get_precision('Account'))

    amended_sale = fields.Float(string="Amended Sale", digits=dp.get_precision('Account'))
    amended_cost = fields.Float(string="Amended Cost", digits=dp.get_precision('Account'))
    amended_profit = fields.Float(string="Estimated Profit", digits=dp.get_precision('Account'))
    amended_mp = fields.Float(string="Returned MP")
    amended_prof = fields.Float(string="Profit Without MP")

    wip = fields.Float(string="WIP", digits=dp.get_precision('Account'))
    estimated_profit = fields.Float(string="Estimated Cost", digits=dp.get_precision('Account'))
    collected_amount = fields.Float(string="Collected Amount", digits=dp.get_precision('Account'))

    actual_sale = fields.Float(string="Actual Sale", digits=dp.get_precision('Account'))
    actual_cost = fields.Float(string="Actual Cost", digits=dp.get_precision('Account'))
    actual_profit = fields.Float(string="Actual Profit", digits=dp.get_precision('Account'))
    actual_mp = fields.Float(string="Actual Manpower", digits=dp.get_precision('Account'))
    date_start = fields.Date(string="Planned Date Start")
    date_end = fields.Date(string="PMO Expected Closing Date")
    closing_date = fields.Date(string="Actual Closing Date")
    contract_status = fields.Selection([('template', 'Template'), ('draft', 'New'), ('open', 'In Progress'), ('pending', 'To Renew'), ('close', 'Closed'), ('sign_off', 'Sign Off'), ('cancelled', 'Cancelled'), ('cancel', 'Cancelled(Component)')], string="Contract Status")
    contract_start_date = fields.Date(string="Contract Start Date")
    contract_end_date = fields.Date(string="Contract End Date")
    project_type = fields.Selection([('amc', 'AMC'), ('project', 'Project')], string="Type")
    status = fields.Selection([('Open', 'Open'), ('Inactive', 'Inactive'), ('Closed', 'Closed')], string="Status")
    po_status = fields.Selection([('waiting_po', 'Waiting P.O'), ('special_approval', 'Special Approval From GM'), ('available', 'Available'), ('credit', 'Customer Credit')], 'Customer PO Status')
    invoiced_amnt = fields.Float(string="Invoiced Amount", digits=dp.get_precision('Account'))
    rebate_amnt = fields.Float(string="Rebate Amount", digits=dp.get_precision('Account'))

    @api.multi
    def btn_open_project(self):

        return {
            'view_type': 'form',
            'view_mode': 'form',
            'res_model': 'project.project',
            'res_id': self.project_id and self.project_id.id or False,
            'type': 'ir.actions.act_window',
            'target': 'new',

        }

    @api.multi
    def btn_open_analytic(self):

        return {
            'view_type': 'form',
            'view_mode': 'form',
            'res_model': 'account.analytic.account',
            'res_id': self.analytic_account_id and self.analytic_account_id.id or False,
            'type': 'ir.actions.act_window',
            'target': 'new',

        }

    @api.multi
    def btn_open_cost(self):

        return {
            'view_type': 'form',
            'view_mode': 'form',
            'res_model': 'od.cost.sheet',
            'res_id': self.cost_sheet_id and self.cost_sheet_id.id or False,
            'type': 'ir.actions.act_window',
            'target': 'new',

        }