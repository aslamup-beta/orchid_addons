# -*- coding: utf-8 -*-
"""Makes the Commercial Proposal PDF independent of the network and of the logo size.

wkhtmltopdf opens the header and the footer again for EVERY page. Each time it
  1. downloads the Odoo CSS files over HTTP (from report.url / web.base.url), and
  2. decodes the full size logo in memory.
A slow or unreachable URL, or a large logo under the worker memory limit, makes
the logo, header or footer disappear on some pages without any error.

The proposal has all its CSS inside the template, so the CSS files are not needed.
Only HTML that contains the proposal markers is changed: other reports are untouched.
"""
import base64
import logging
import re
from io import BytesIO

from PIL import Image

from openerp.osv import osv

_logger = logging.getLogger(__name__)

# printed logo is about 100 pt wide, so 1000 px is far above print quality
MAX_LOGO_WIDTH = 1000

RE_LINK = re.compile(r'<link\b[^>]*>', re.I)
RE_BASE = re.compile(r'<base\b[^>]*>(?:\s*</base>)?', re.I)
RE_SCRIPT_SRC = re.compile(r'<script\b[^>]*\bsrc\s*=[^>]*>\s*</script>', re.I)
RE_DATA_IMAGE = re.compile(r'data:image/[a-z+.-]+;base64,([A-Za-z0-9+/=\s]+)', re.I)

HEADER_MARK = 'class="bph"'
BODY_MARK = 'class="bp"'
FOOTER_MARK = 'class="bpf"'


def remove_downloads(html, keep_base=False):
    """Remove every external CSS / JS file, so that nothing is downloaded."""
    html = RE_LINK.sub('', html)
    html = RE_SCRIPT_SRC.sub('', html)
    if not keep_base:
        html = RE_BASE.sub('', html)
    return html


def shrink_images(html, cache):
    """Reduce embedded images that are wider than MAX_LOGO_WIDTH."""
    def replace(match):
        data = match.group(1)
        if data not in cache:
            cache[data] = match.group(0)
            try:
                image = Image.open(BytesIO(base64.b64decode(data)))
                width, height = image.size
                if width > MAX_LOGO_WIDTH:
                    image = image.convert('RGBA')
                    new_height = max(1, int(round(height * float(MAX_LOGO_WIDTH) / width)))
                    image = image.resize((MAX_LOGO_WIDTH, new_height), Image.BICUBIC if width < 2000
                                         else getattr(Image, 'ANTIALIAS', getattr(Image, 'LANCZOS', Image.BICUBIC)))
                    output = BytesIO()
                    image.save(output, 'PNG')
                    cache[data] = 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode('ascii')
            except Exception:
                _logger.warning('Commercial Proposal: logo could not be resized, original is used', exc_info=True)
        return cache[data]
    return RE_DATA_IMAGE.sub(replace, html)


class Report(osv.Model):
    _inherit = 'report'

    def _run_wkhtmltopdf(self, cr, uid, headers, footers, bodies, *args, **kwargs):
        cache = {}
        new_headers = []
        for html in headers or []:
            if HEADER_MARK in html:
                html = shrink_images(remove_downloads(html), cache)
            new_headers.append(html)
        new_footers = []
        for html in footers or []:
            if FOOTER_MARK in html:
                html = remove_downloads(html)
            new_footers.append(html)
        new_bodies = []
        for body in bodies or []:
            # normally (record id, html); base is kept for pictures typed in the text fields
            if isinstance(body, tuple):
                if BODY_MARK in body[1]:
                    body = (body[0], remove_downloads(body[1], keep_base=True)) + tuple(body[2:])
            elif BODY_MARK in body:
                body = remove_downloads(body, keep_base=True)
            new_bodies.append(body)
        return super(Report, self)._run_wkhtmltopdf(cr, uid, new_headers, new_footers, new_bodies, *args, **kwargs)
