# -*- coding: utf-8 -*-
"""Actualizar datos de contacto de clientes desde Excel / CSV.

Busca a cada persona por su nombre (sin importar acentos ni mayúsculas) entre los contratantes, asegurados
principales y asegurados de las pólizas, y actualiza su teléfono (el que se usa para WhatsApp), teléfonos de
oficina y casa, correo, RFC, fecha de nacimiento y nombre corto.
"""

import base64
import csv
import io
import re
import unicodedata
from datetime import date, datetime

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError

HEADERS = {
    "name": ("contratante", "nombre", "cliente", "asegurado", "nombre completo", "name"),
    "email": ("mail", "correo", "email", "correo electronico", "e-mail"),
    "mobile": ("movil", "celular", "whatsapp", "cel", "telefono movil", "telefono celular"),
    "office": ("oficina", "telefono oficina", "tel oficina"),
    "home": ("casa", "telefono casa", "tel casa", "telefono particular", "telefono"),
    "vat": ("rfc",),
    "nickname": ("nickname", "apodo", "nombre corto", "como le dicen"),
    "birthdate": ("fecha nacimiento", "fecha de nacimiento", "nacimiento", "cumpleanos"),
}


def norm(text):
    text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Za-z0-9 ]", " ", text).upper().split())


def clean_phone(value):
    if value in (None, ""):
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 12 and digits.startswith("52"):
        digits = digits[2:]
    if len(digits) == 13 and digits.startswith("521"):
        digits = digits[3:]
    if len(digits) == 10:
        return "%s %s %s" % (digits[:3], digits[3:6], digits[6:])
    return digits if len(digits) >= 7 else ""


def parse_date(value):
    if not value:
        return False
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return False


class InsuranceContactImport(models.TransientModel):
    _name = "insurance.contact.import"
    _description = "Actualizar datos de contacto de clientes desde Excel"

    file = fields.Binary(string="Archivo (Excel o CSV)", required=True)
    filename = fields.Char()
    overwrite = fields.Boolean(
        string="Reemplazar datos que ya existen", default=True,
        help="Activo: el dato del archivo reemplaza al que ya tiene el cliente. "
             "Inactivo: solo se llenan los datos que están vacíos.")
    update_email = fields.Boolean(string="Correo", default=True)
    update_vat = fields.Boolean(string="RFC", default=True)
    update_birthdate = fields.Boolean(string="Fecha de nacimiento", default=True)
    update_nickname = fields.Boolean(string="Nombre corto (para saludos)", default=True)
    state = fields.Selection([("draft", "Archivo"), ("review", "Revisión"), ("done", "Listo")], default="draft")
    summary = fields.Html(readonly=True, sanitize=False)
    unmatched = fields.Text(readonly=True)

    # ------------------------------------------------------------------ lectura
    def _rows(self):
        self.ensure_one()
        raw = base64.b64decode(self.file or b"")
        name = (self.filename or "").lower()
        rows = []
        if name.endswith((".xlsx", ".xlsm")) or raw[:2] == b"PK":
            try:
                import openpyxl  # noqa: PLC0415
            except ImportError as e:
                raise UserError(_("Falta la librería openpyxl en el servidor para leer Excel; guarda el archivo como CSV.")) from e
            wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
            ws = wb.worksheets[0]
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
        else:
            text = raw.decode("utf-8-sig", errors="replace")
            dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t") if text else csv.excel
            rows = [list(r) for r in csv.reader(io.StringIO(text), dialect)]
        rows = [r for r in rows if any(c not in (None, "") for c in r)]
        if not rows:
            raise UserError(_("El archivo está vacío."))
        header = [norm(h).lower() for h in rows[0]]
        cols = {}
        for key, names in HEADERS.items():
            for i, h in enumerate(header):
                if h in names and key not in cols and i not in cols.values():
                    cols[key] = i
        if "name" not in cols:
            raise UserError(_("No encuentro la columna del nombre (CONTRATANTE, NOMBRE o CLIENTE) en la primera fila."))
        out = []
        for r in rows[1:]:
            item = {k: (r[i] if i < len(r) else None) for k, i in cols.items()}
            if norm(item.get("name")):
                out.append(item)
        return out, cols

    def _partner_index(self):
        """Nombre normalizado → personas de las pólizas (contratantes, asegurados principales y asegurados)."""
        Policy = self.env["insurance.policy"].sudo().with_context(active_test=False)
        policies = Policy.search([])
        partners = policies.mapped("partner_id") | policies.mapped("insured_partner_id")
        partners |= policies.mapped("member_ids.partner_id")
        index = {}
        empty = self.env["res.partner"]
        for partner in partners:
            key = norm(partner.name)
            index[key] = index.get(key, empty) | partner
        return index

    def _plan(self):
        rows, cols = self._rows()
        index = self._partner_index()
        plan, missing = [], []
        for item in rows:
            key = norm(item["name"])
            partners = index.get(key)
            if not partners:
                missing.append(str(item["name"]).strip())
                continue
            plan.append((item, partners))
        return plan, missing, cols

    def _vals_for(self, item, partner):
        vals = {}

        def put(field, value):
            if field not in partner._fields or value in (None, "", False):
                return
            if self.overwrite or not partner[field]:
                if partner[field] != value:
                    vals[field] = value
        mobile = clean_phone(item.get("mobile"))
        office = clean_phone(item.get("office"))
        home = clean_phone(item.get("home"))
        # el teléfono principal (WhatsApp, llamadas, cobranza) es el móvil; si no hay, casa u oficina
        put("phone", mobile or home or office)
        put("insurance_phone_office", office)
        put("insurance_phone_home", home)
        if self.update_email:
            email = str(item.get("email") or "").strip().lower()
            if re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                put("email", email)
        if self.update_vat:
            vat = re.sub(r"[^A-Z0-9&Ñ]", "", str(item.get("vat") or "").upper())
            if 12 <= len(vat) <= 13:
                put("vat", vat)
        if self.update_birthdate:
            put("mx_birth_date", parse_date(item.get("birthdate")))
        if self.update_nickname:
            nick = " ".join(str(item.get("nickname") or "").split()).title()
            put("insurance_nickname", nick[:60])
        return vals

    # ------------------------------------------------------------------ acciones
    def action_review(self):
        self.ensure_one()
        plan, missing, cols = self._plan()
        changes = sum(1 for item, partners in plan for p in partners if self._vals_for(item, p))
        phones = sum(1 for item, partners in plan for p in partners if "phone" in self._vals_for(item, p))
        found = [k for k in HEADERS if k in cols]
        labels = {"name": "Nombre", "email": "Correo", "mobile": "Móvil", "office": "Oficina", "home": "Casa",
                  "vat": "RFC", "nickname": "Nombre corto", "birthdate": "Nacimiento"}
        self.write({
            "state": "review",
            "summary": Markup(
                "<ul><li><b>%s</b> filas en el archivo · columnas: %s</li>"
                "<li><b>%s</b> encontradas entre los clientes de las pólizas (%s personas)</li>"
                "<li><b>%s</b> personas cambiarán algún dato · <b>%s</b> teléfonos nuevos o corregidos</li>"
                "<li><b>%s</b> sin coincidencia (abajo la lista)</li></ul>") % (
                len(plan) + len(missing), ", ".join(labels[k] for k in found), len(plan),
                sum(len(p) for _i, p in plan), changes, phones, len(missing)),
            "unmatched": "\n".join(missing) or False,
        })
        return self._reopen()

    def action_apply(self):
        self.ensure_one()
        plan, missing, _cols = self._plan()
        updated = 0
        for item, partners in plan:
            for partner in partners:
                vals = self._vals_for(item, partner)
                if vals:
                    partner.sudo().write(vals)
                    updated += 1
        self.write({
            "state": "done",
            "summary": Markup("<p><b>Listo:</b> se actualizaron <b>%s</b> clientes. %s</p>") % (
                updated, escape(_("%s nombres del archivo no se encontraron.") % len(missing)) if missing else ""),
            "unmatched": "\n".join(missing) or False,
        })
        return self._reopen()

    def action_back(self):
        self.write({"state": "draft", "summary": False, "unmatched": False})
        return self._reopen()

    def _reopen(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": self._name,
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
            "name": _("Actualizar contactos de clientes"),
        }


class ResPartnerContactExtra(models.Model):
    _inherit = "res.partner"

    insurance_phone_office = fields.Char(string="Teléfono oficina")
    insurance_phone_home = fields.Char(string="Teléfono casa")
    insurance_nickname = fields.Char(string="Nombre corto", help="Cómo saludarlo: se usa en WhatsApp y en los mensajes masivos.")
