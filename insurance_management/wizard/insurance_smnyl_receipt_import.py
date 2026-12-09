# -*- coding: utf-8 -*-
"""Asistente: importar recibos y cobranza del portal Seguros Monterrey."""

import base64
from html import escape

from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models import insurance_smnyl_receipt as receipts


def result_html(counts, missing):
    parts = [
        "<p><b>%s</b> renglones leídos · %s nuevos · %s actualizados · %s pólizas actualizadas · %s pagos reflejados en Cobranza.</p>"
        % (counts["rows"], counts["created"], counts["updated"], counts["policies"], counts["paid"]),
    ]
    if missing:
        parts.append("<p class='text-warning'>%s</p><p><small>%s</small></p>" % (
            escape(_("Estas pólizas no están en Vive Seguro (impórtalas primero con «Importar del portal Seguros Monterrey»); sus recibos quedaron guardados y se ligarán solos al importar de nuevo:")),
            escape(", ".join(missing[:80]) + (" …" if len(missing) > 80 else ""))))
    return "".join(parts)


class InsuranceSmnylReceiptImport(models.TransientModel):
    _name = "insurance.smnyl.receipt.import"
    _description = "Importar recibos y cobranza de Seguros Monterrey"

    attachment_ids = fields.Many2many("ir.attachment", string="Archivos")
    state = fields.Selection([("draft", "Por importar"), ("done", "Listo")], default="draft")
    result_html = fields.Html(string="Resultado", readonly=True, sanitize=False)

    def action_import(self):
        self.ensure_one()
        if not self.attachment_ids:
            raise UserError(_("Sube el .csv del script o la página guardada del portal (.html / .xls)."))
        files = [(att.name, base64.b64decode(att.datas or b"")) for att in self.attachment_ids]
        counts, missing, cartera_html = self.env["insurance.smnyl.receipt"].import_files(files)
        if not counts["rows"] and not cartera_html:
            raise UserError(_("No reconocí los archivos: sube los .csv que descarga el script o la página guardada del portal."))
        self.write({"state": "done", "result_html": (("<h5>Cartera</h5>" + cartera_html) if cartera_html else "")
                    + ("<h5>Recibos y pagos</h5>" + result_html(counts, missing) if counts["rows"] else "")})
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id,
                "view_mode": "form", "target": "new"}
