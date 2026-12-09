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
        rows = []
        for att in self.attachment_ids:
            rows += receipts.parse_file(base64.b64decode(att.datas or b""))
        if not rows:
            raise UserError(_("No encontré la tabla de «Consulta de Recibos» ni de «Cobranza Referenciada» en los archivos."))
        counts, missing = self.env["insurance.smnyl.receipt"].import_rows(rows)
        self.write({"state": "done", "result_html": result_html(counts, missing)})
        return {"type": "ir.actions.act_window", "res_model": self._name, "res_id": self.id,
                "view_mode": "form", "target": "new"}
