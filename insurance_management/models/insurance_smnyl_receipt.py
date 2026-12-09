# -*- coding: utf-8 -*-
"""Recibos y cobranza del portal de agentes Seguros Monterrey (SMNYL).

Se alimenta con lo que el agente consulta en el portal con SU sesión:
* «Consultas › Recibos» (Gastos Médicos y Vida): prima al cobro, fecha límite, fecha de pago y estatus.
* «Consulta de Cobranza Referenciada»: conducto/subconducto, estatus de cobranza, número de intento,
  fecha, importe y estatus del último intento.

Llega como el .csv del script «descargar_recibos_smnyl.js» o como la página guardada (.html / .xls).
No se guardan datos de tarjeta / CLABE, teléfono ni correo del portal.

Al importar: cada recibo queda ligado a su póliza, la póliza muestra su resumen (prima al cobro,
estatus, último intento) y los recibos «Cobrado» con fecha de pago se reflejan en Cobranza (cuota
pagada y pago confirmado), lo que también alimenta «Pólizas de primer año».
"""

import csv
import io
import re

from lxml import html as lxml_html

from odoo import _, api, fields, models

from . import smnyl_portal_parser as smnyl

CSV_COLUMNS = [
    "fuente", "poliza", "ramo", "recibo", "fecha_vencimiento", "conducto", "subconducto", "tipo_recibo",
    "forma_pago", "moneda", "contratante", "prima_al_cobro", "fecha_limite_pago", "fecha_pago", "centro_pago",
    "estatus", "estatus_cobranza", "fecha_ultimo_intento", "numero_intento", "importe_ultimo_intento",
    "estatus_ultimo_intento", "en_proceso", "fecha_procesamiento",
    # Vida flexible / universal: «Detalle Ingresos» y «Periodos» de la póliza
    "fecha_ingreso", "importe_pagado", "tipo_cambio", "importe_udi", "tipo_pago",
    "anualidad", "desde", "hasta", "prima_basica", "prima_adicional", "pagos_ingresados",
]
# encabezado del portal (normalizado) → columna
HEADERS = {
    "ramo": "ramo",
    "no poliza": "poliza", "poliza": "poliza", "no. poliza": "poliza",
    "recibo": "recibo",
    "fecha de vencimiento": "fecha_vencimiento",
    "conducto de cobro": "conducto",
    "subconducto de cobro": "subconducto",
    "tipo de recibo": "tipo_recibo",
    "forma de pago": "forma_pago",
    "moneda": "moneda",
    "contratante": "contratante",
    "prima al cobro": "prima_al_cobro",
    "fecha limite de pago": "fecha_limite_pago",
    "fecha de pago": "fecha_pago",
    "centro de pago": "centro_pago",
    "estatus": "estatus",
    "estatus cobranza": "estatus_cobranza",
    "fecha ultimo intento": "fecha_ultimo_intento",
    "numero de intento": "numero_intento",
    "importe ultimo intento m.n.(*)": "importe_ultimo_intento",
    "importe ultimo intento m.n.": "importe_ultimo_intento",
    "importe ultimo intento": "importe_ultimo_intento",
    "estatus ultimo intento": "estatus_ultimo_intento",
    "en proceso(**)": "en_proceso", "en proceso": "en_proceso",
    "fecha de procesamiento": "fecha_procesamiento",
    "fecha de ingreso": "fecha_ingreso",
    "importe pagado": "importe_pagado",
    "moneda pago": "moneda",
    "tipo cambio del pago": "tipo_cambio",
    "tipo de cambio": "tipo_cambio",
    "importe udi": "importe_udi",
    "tipo de pago": "tipo_pago",
    "anualidad": "anualidad",
    "desde": "desde",
    "hasta": "hasta",
    "prima basica": "prima_basica",
    "prima adicional": "prima_adicional",
    "pagos ingresados": "pagos_ingresados",
}
PAGE_POLICY_RE = re.compile(r"n[uú]mero de p[oó]liza\s*:?\s*([A-Z]{2}\d{7,12})", re.I)
POLICY_RE = re.compile(r"\b([A-Z]{2}\d{7,12})\b")


def _header_key(text):
    key = smnyl.norm(text)
    if key in HEADERS:
        return HEADERS[key]
    key = re.sub(r"[^a-z ]", "", key).strip()
    key = " ".join(key.split())
    for label, col in HEADERS.items():
        if re.sub(r"[^a-z ]", "", label).strip() == key:
            return col
    return None


def _source(cols, page_policy=False):
    cols = set(cols)
    if "fecha_ingreso" in cols:
        return "ingresos"
    if {"anualidad", "prima_basica"} <= cols or {"anualidad", "pagos_ingresados"} <= cols:
        return "periodo"
    if "poliza" not in cols and not page_policy:
        return None
    if {"estatus_cobranza", "numero_intento", "estatus_ultimo_intento", "fecha_ultimo_intento"} & set(cols):
        return "cobranza"
    if {"prima_al_cobro", "fecha_pago", "fecha_limite_pago"} & set(cols):
        return "recibos"
    return None


def _cell_text(cell):
    return " ".join(" ".join(t.split()) for t in cell.itertext() if t and t.strip())


def parse_html(data):
    """Lee las tablas de «Consulta de Recibos» y «Consulta de Cobranza Referenciada»."""
    text = smnyl.decode(data)
    try:
        doc = lxml_html.fromstring(text)
    except Exception:  # noqa: BLE001
        return []
    page_match = PAGE_POLICY_RE.search(" ".join(doc.text_content().split()))
    page_policy = page_match.group(1).upper() if page_match else ""
    out = []
    for table in doc.iter("table"):
        rows = table.xpath("./tr|./tbody/tr|./thead/tr")
        header, source = None, None
        for tr in rows:
            cells = tr.xpath("./td|./th")
            texts = [_cell_text(c) for c in cells]
            if header is None:
                cols = [_header_key(t) for t in texts]
                found = _source([c for c in cols if c], bool(page_policy))
                if found:
                    header, source = cols, found
                continue
            row = {"fuente": source}
            for idx, col in enumerate(header):
                if col and idx < len(texts):
                    row[col] = texts[idx]
            row = _finish(row, page_policy)
            if row:
                out.append(row)
    if not out and "rechazo bancario" in smnyl.norm(doc.text_content()):
        out = parse_rechazo(doc, page_policy)
    return out


RECHAZO_HEADERS = {
    "fecha": "fecha_ultimo_intento", "fecha de rechazo": "fecha_ultimo_intento", "fecha rechazo": "fecha_ultimo_intento",
    "fecha de intento": "fecha_ultimo_intento", "fecha del intento": "fecha_ultimo_intento", "fecha de cobro": "fecha_ultimo_intento",
    "fecha de aplicacion": "fecha_ultimo_intento", "intento": "numero_intento", "no intento": "numero_intento",
    "no de intento": "numero_intento", "numero de intento": "numero_intento", "num intento": "numero_intento",
    "numero intento": "numero_intento", "intentos": "numero_intento", "motivo": "estatus_ultimo_intento",
    "motivo de rechazo": "estatus_ultimo_intento", "motivo rechazo": "estatus_ultimo_intento", "causa": "estatus_ultimo_intento",
    "causa de rechazo": "estatus_ultimo_intento", "descripcion": "estatus_ultimo_intento",
    "descripcion del rechazo": "estatus_ultimo_intento", "descripcion rechazo": "estatus_ultimo_intento",
    "rechazo": "estatus_ultimo_intento", "estatus": "estatus_cobranza", "estado": "estatus_cobranza",
    "importe": "importe_ultimo_intento", "importe rechazado": "importe_ultimo_intento", "monto": "importe_ultimo_intento",
    "prima": "importe_ultimo_intento", "recibo": "recibo", "no recibo": "recibo", "numero de recibo": "recibo",
    "conducto": "conducto", "conducto de cobro": "conducto", "fecha de vencimiento": "fecha_vencimiento",
    "vencimiento": "fecha_vencimiento", "moneda": "moneda", "poliza": "poliza", "no poliza": "poliza",
}


def _plain(text):
    return " ".join(re.sub(r"[^a-z ]", " ", smnyl.norm(text)).split())


def parse_rechazo(doc, page_policy=""):
    """«Servicios › Portal › Consulta › Rechazo bancario»: intentos de cobro rechazados."""
    out = []
    for table in doc.iter("table"):
        header = None
        for tr in table.xpath("./tr|./tbody/tr|./thead/tr"):
            texts = [_cell_text(c) for c in tr.xpath("./td|./th")]
            if header is None:
                cols = [RECHAZO_HEADERS.get(_plain(t)) for t in texts]
                found = {c for c in cols if c}
                if "fecha_ultimo_intento" in found and len(found) >= 2 and len(texts) <= 20:
                    header = cols
                continue
            row = {"fuente": "cobranza"}
            for idx, col in enumerate(header):
                if col and idx < len(texts):
                    row[col] = texts[idx]
            if not smnyl.parse_date(row.get("fecha_ultimo_intento")):
                continue
            row.setdefault("estatus_cobranza", "Rechazado")
            row = _finish(row, page_policy)
            if row:
                out.append(row)
    return out


def _finish(row, page_policy=""):
    """Póliza del renglón (o de la página) y descarte de totales / renglones vacíos."""
    match = POLICY_RE.search((row.get("poliza") or "").upper()) or POLICY_RE.search(page_policy or "")
    if not match:
        return None
    row["poliza"] = match.group(1)
    if row.get("fuente") == "ingresos" and not smnyl.parse_date(row.get("fecha_ingreso")):
        return None
    if row.get("fuente") == "periodo" and not smnyl.parse_date(row.get("desde")):
        return None
    return row


def parse_csv(data):
    text = smnyl.decode(data).lstrip("﻿")
    sample = text[:2000]
    delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    out = []
    for raw in reader:
        row = {}
        for key, value in raw.items():
            if key is None:
                continue
            col = key.strip().lower()
            col = col if col in CSV_COLUMNS else _header_key(key)
            if col:
                row[col] = (value or "").strip()
        if not row.get("fuente"):
            row["fuente"] = _source([k for k, v in row.items() if v] + ["poliza"]) or "recibos"
        row = _finish(row)
        if row:
            out.append(row)
    return out


def detect(data):
    head = smnyl.decode(data[:4000] if isinstance(data, bytes) else data[:4000]).lstrip("﻿")
    first = smnyl.norm(head.split("\n", 1)[0])
    if first.startswith(("fuente", '"fuente"')) or ("poliza" in first and ("prima al cobro" in first or "intento" in first)):
        return "csv"
    if "<table" in head.lower() or "<html" in head.lower() or "<!doctype" in head.lower():
        return "html"
    return None


def parse_file(data):
    kind = detect(data)
    if kind == "csv":
        return parse_csv(data)
    if kind == "html" or b"<table" in (data if isinstance(data, bytes) else data.encode()).lower():
        return parse_html(data)
    return []


class InsuranceSmnylReceipt(models.Model):
    _name = "insurance.smnyl.receipt"
    _description = "Recibo / cobranza del portal Seguros Monterrey"
    _order = "policy_number, due_date desc, attempt_date desc, id desc"
    _rec_name = "display_label"

    key = fields.Char(required=True, index=True, copy=False)
    source = fields.Selection([("recibos", "Consulta de recibos"), ("cobranza", "Cobranza referenciada"),
                               ("ingresos", "Detalle de ingresos (flexibles)"), ("periodo", "Periodo / anualidad")],
                              string="Origen", required=True, index=True)
    policy_number = fields.Char(string="Póliza (portal)", required=True, index=True)
    policy_id = fields.Many2one("insurance.policy", string="Póliza", index=True, ondelete="cascade")
    partner_id = fields.Many2one(related="policy_id.partner_id", store=True, string="Cliente")
    ramo = fields.Char(string="Ramo")
    receipt_number = fields.Char(string="Recibo")
    due_date = fields.Date(string="Fecha de vencimiento")
    conduct = fields.Char(string="Conducto de cobro")
    subconduct = fields.Char(string="Subconducto")
    receipt_type = fields.Char(string="Tipo de recibo")
    payment_form = fields.Char(string="Forma de pago")
    currency_text = fields.Char(string="Moneda")
    contractor = fields.Char(string="Contratante (portal)")
    amount = fields.Float(string="Prima al cobro", digits=(16, 2))
    limit_date = fields.Date(string="Fecha límite de pago")
    payment_date = fields.Date(string="Fecha de pago")
    payment_center = fields.Char(string="Centro de pago")
    status = fields.Char(string="Estatus del recibo")
    billing_status = fields.Char(string="Estatus de cobranza")
    attempt_date = fields.Date(string="Fecha último intento")
    attempt_no = fields.Integer(string="Número de intento")
    attempt_amount = fields.Float(string="Importe último intento (M.N.)", digits=(16, 2))
    attempt_status = fields.Char(string="Estatus último intento")
    in_process = fields.Char(string="En proceso")
    process_date = fields.Date(string="Fecha de procesamiento")
    exchange_rate = fields.Float(string="Tipo de cambio del pago", digits=(16, 6))
    udi_amount = fields.Float(string="Importe UDI", digits=(16, 2))
    payment_type = fields.Char(string="Tipo de pago")
    annuity = fields.Integer(string="Anualidad")
    period_from = fields.Date(string="Periodo desde")
    period_to = fields.Date(string="Periodo hasta")
    basic_premium = fields.Float(string="Prima básica", digits=(16, 2))
    additional_premium = fields.Float(string="Prima adicional", digits=(16, 2))
    paid_total = fields.Float(string="Pagos ingresados", digits=(16, 2))
    synced_at = fields.Datetime(string="Actualizado el", default=fields.Datetime.now)
    display_label = fields.Char(compute="_compute_display_label")

    _key_uniq = models.Constraint("unique(key)", "Este recibo ya está registrado.")

    @api.depends("policy_number", "receipt_number", "due_date", "attempt_date")
    def _compute_display_label(self):
        for rec in self:
            when = rec.due_date or rec.attempt_date
            rec.display_label = "%s · %s%s" % (
                rec.policy_number, ("recibo %s" % rec.receipt_number) if rec.receipt_number else _("cobro"),
                (" · %s" % when.strftime("%d/%m/%Y")) if when else "")

    @property
    def is_paid(self):
        return smnyl.norm(self.status) in ("cobrado", "pagado", "aplicado")

    def money_text(self, value=None):
        value = self.amount if value is None else value
        cur = smnyl.norm(self.currency_text)
        if not value:
            return "—"
        if cur in ("", "peso", "pesos", "mxn", "m.n.", "mn"):
            return "$ {:,.2f}".format(value)
        return "{:,.2f} {}".format(value, self.currency_text)

    # ------------------------------------------------------------------ importación
    @api.model
    def _vals_from_row(self, row):
        d, a = smnyl.parse_date, smnyl.parse_amount
        attempt = a(row.get("numero_intento"))
        currency = row.get("moneda") or ""
        vals = {
            "source": row.get("fuente") if row.get("fuente") in ("recibos", "cobranza", "ingresos", "periodo") else "recibos",
            "policy_number": row["poliza"],
            "ramo": row.get("ramo") or False,
            "receipt_number": (row.get("recibo") or "").strip() or False,
            "due_date": d(row.get("fecha_vencimiento")),
            "conduct": row.get("conducto") or False,
            "subconduct": row.get("subconducto") or False,
            "receipt_type": row.get("tipo_recibo") or False,
            "payment_form": row.get("forma_pago") or False,
            "currency_text": currency or False,
            "contractor": row.get("contratante") or False,
            "amount": a(row.get("prima_al_cobro")),
            "limit_date": d(row.get("fecha_limite_pago")),
            "payment_date": d(row.get("fecha_pago")),
            "payment_center": row.get("centro_pago") or False,
            "status": row.get("estatus") or False,
            "billing_status": row.get("estatus_cobranza") or False,
            "attempt_date": d(row.get("fecha_ultimo_intento")),
            "attempt_no": int(round(attempt)) if attempt else 0,
            "attempt_amount": a(row.get("importe_ultimo_intento")),
            "attempt_status": row.get("estatus_ultimo_intento") or False,
            "in_process": row.get("en_proceso") or False,
            "process_date": d(row.get("fecha_procesamiento")),
        }
        if vals["source"] == "ingresos":
            vals.update({
                "payment_date": d(row.get("fecha_ingreso")), "amount": a(row.get("importe_pagado")),
                "exchange_rate": a(row.get("tipo_cambio")), "udi_amount": a(row.get("importe_udi")),
                "payment_type": row.get("tipo_pago") or False,
            })
            vals["key"] = "I|%s|%s|%.2f|%s" % (vals["policy_number"], vals["payment_date"] or "", vals["amount"],
                                               vals["payment_center"] or "")
            return vals
        if vals["source"] == "periodo":
            annuity = a(row.get("anualidad"))
            vals.update({
                "annuity": int(annuity) if annuity else 0, "period_from": d(row.get("desde")),
                "period_to": d(row.get("hasta")), "basic_premium": a(row.get("prima_basica")),
                "additional_premium": a(row.get("prima_adicional")), "paid_total": a(row.get("pagos_ingresados")),
            })
            vals["key"] = "P|%s|%s" % (vals["policy_number"], vals["period_from"] or "")
            return vals
        if vals["source"] == "cobranza" and vals["receipt_number"]:
            vals["key"] = "C|%s|%s|%s|%s" % (vals["policy_number"], vals["receipt_number"], vals["due_date"] or "",
                                              vals["attempt_date"] or "")
        elif vals["source"] == "cobranza":
            # sin número de recibo (p. ej. TDD): el intento + importe identifican el cobro
            vals["key"] = "C|%s||%s|%s|%.2f" % (vals["policy_number"], vals["due_date"] or "",
                                                 vals["attempt_date"] or "", vals["attempt_amount"])
        else:
            vals["key"] = "R|%s|%s|%s" % (vals["policy_number"], vals["receipt_number"] or "", vals["due_date"] or "")
        return vals

    @api.model
    def import_files(self, files):
        """files: [(nombre, bytes)]. Cartera (csv del script / lista / detalle) primero, luego recibos y pagos.

        Devuelve (counts, missing, cartera_html)."""
        import base64
        from . import smnyl_portal_parser as cartera_parser
        receipt_rows, cartera = [], []
        for name, data in files:
            rows = parse_file(data)
            if rows:
                receipt_rows += rows
            elif cartera_parser.detect(data):
                cartera.append((name, data))
        cartera_html = ""
        if cartera:
            wiz = self.env["insurance.smnyl.import"].sudo().create({
                "attachment_ids": [(0, 0, {"name": name or "cartera.csv", "datas": base64.b64encode(data)})
                                   for name, data in cartera],
            })
            wiz.action_import()
            cartera_html = str(wiz.result_html or "").split("<table")[0]
        counts, missing = ({"rows": 0, "created": 0, "updated": 0, "paid": 0, "policies": 0}, [])
        if receipt_rows:
            counts, missing = self.import_rows(receipt_rows)
        return counts, missing, cartera_html

    @api.model
    def import_rows(self, rows):
        """Crea / actualiza los recibos, los liga a la póliza y refleja los pagos en Cobranza."""
        Policy = self.env["insurance.policy"].sudo().with_context(active_test=False)
        Receipt = self.sudo()
        counts = {"rows": 0, "created": 0, "updated": 0, "paid": 0, "policies": 0}
        missing = set()
        touched = Policy.browse()
        policy_cache = {}
        seen = set()
        for row in rows:
            vals = self._vals_from_row(row)
            if vals["key"] in seen:
                continue
            seen.add(vals["key"])
            counts["rows"] += 1
            number = vals["policy_number"]
            if number not in policy_cache:
                policy_cache[number] = Policy.search([("name", "=", number)], limit=1)
            policy = policy_cache[number]
            vals["policy_id"] = policy.id or False
            vals["synced_at"] = fields.Datetime.now()
            if not policy:
                missing.add(number)
            existing = Receipt.search([("key", "=", vals["key"])], limit=1)
            if existing:
                existing.write(vals)
                counts["updated"] += 1
            else:
                Receipt.create(vals)
                counts["created"] += 1
            touched |= policy
        counts["policies"] = len(touched)
        counts["paid"] = touched._smnyl_apply_receipts()
        return counts, sorted(missing)


class InsurancePolicySmnyl(models.Model):
    _inherit = "insurance.policy"

    smnyl_receipt_ids = fields.One2many("insurance.smnyl.receipt", "policy_id", string="Recibos en Seguros Monterrey")
    smnyl_status = fields.Char(string="Estatus del recibo (SMNYL)", copy=False)
    smnyl_amount = fields.Float(string="Prima al cobro (SMNYL)", digits=(16, 2), copy=False)
    smnyl_currency = fields.Char(string="Moneda (SMNYL)", copy=False)
    smnyl_due_date = fields.Date(string="Vencimiento del recibo (SMNYL)", copy=False)
    smnyl_limit_date = fields.Date(string="Fecha límite de pago (SMNYL)", copy=False)
    smnyl_paid_on = fields.Date(string="Última fecha de pago (SMNYL)", copy=False)
    smnyl_attempt_no = fields.Integer(string="Número de intento (SMNYL)", copy=False)
    smnyl_attempt_status = fields.Char(string="Estatus último intento (SMNYL)", copy=False)
    smnyl_attempt_date = fields.Date(string="Fecha último intento (SMNYL)", copy=False)
    smnyl_billing_status = fields.Char(string="Estatus de cobranza (SMNYL)", copy=False)
    smnyl_conduct = fields.Char(string="Conducto de cobro (SMNYL)", copy=False)
    smnyl_synced_at = fields.Datetime(string="Actualizado desde SMNYL", copy=False)
    # vida flexible / universal
    smnyl_annuity = fields.Integer(string="Anualidad (SMNYL)", copy=False)
    smnyl_period_from = fields.Date(string="Periodo desde (SMNYL)", copy=False)
    smnyl_period_to = fields.Date(string="Periodo hasta (SMNYL)", copy=False)
    smnyl_basic_premium = fields.Float(string="Prima básica (SMNYL)", digits=(16, 2), copy=False)
    smnyl_additional_premium = fields.Float(string="Prima adicional (SMNYL)", digits=(16, 2), copy=False)
    smnyl_paid_total = fields.Float(string="Pagos ingresados del periodo (SMNYL)", digits=(16, 2), copy=False)
    smnyl_income_date = fields.Date(string="Último ingreso (SMNYL)", copy=False)
    smnyl_income_amount = fields.Float(string="Importe del último ingreso", digits=(16, 2), copy=False)
    smnyl_income_udi = fields.Float(string="UDI del último ingreso", digits=(16, 2), copy=False)
    smnyl_income_rate = fields.Float(string="Tipo de cambio del último ingreso", digits=(16, 6), copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        policies = super().create(vals_list)
        policies._smnyl_link_orphans()
        return policies

    def write(self, vals):
        res = super().write(vals)
        if "name" in vals and not self.env.context.get("smnyl_linking"):
            self._smnyl_link_orphans()
        return res

    def _smnyl_link_orphans(self):
        """Recibos importados antes de que existiera la póliza: se ligan al crearla o renombrarla."""
        names = [n for n in self.mapped("name") if n]
        if not names:
            return
        orphans = self.env["insurance.smnyl.receipt"].sudo().search(
            [("policy_id", "=", False), ("policy_number", "in", names)])
        if not orphans:
            return
        linked = self.browse()
        for policy in self.with_context(smnyl_linking=True):
            mine = orphans.filtered(lambda r: r.policy_number == policy.name)
            if mine:
                mine.write({"policy_id": policy.id})
                linked |= policy
        linked.with_context(smnyl_linking=True)._smnyl_apply_receipts()

    def _smnyl_apply_receipts(self):
        """Resumen en la póliza y pagos «Cobrado» → cuota pagada / pago confirmado en Cobranza."""
        paid_count = 0
        for policy in self:
            receipts = policy.smnyl_receipt_ids
            rec = receipts.filtered(lambda r: r.source == "recibos" and r.due_date)
            pending = rec.filtered(lambda r: not r.is_paid and smnyl.norm(r.status) not in ("cancelado", "anulado"))
            current = pending.sorted("due_date")[:1] or rec.sorted("due_date", reverse=True)[:1]
            paid = rec.filtered(lambda r: r.is_paid)
            last_paid = paid.sorted(lambda r: (r.payment_date or r.due_date), reverse=True)[:1]
            att = receipts.filtered(lambda r: r.source == "cobranza").sorted(
                lambda r: (r.attempt_date or r.due_date or fields.Date.to_date("1900-01-01"), r.id), reverse=True)[:1]
            vals = {"smnyl_synced_at": fields.Datetime.now()}
            if current:
                vals.update({
                    "smnyl_status": current.status, "smnyl_amount": current.amount,
                    "smnyl_currency": current.currency_text, "smnyl_due_date": current.due_date,
                    "smnyl_limit_date": current.limit_date, "smnyl_conduct": current.conduct,
                })
            if last_paid:
                vals["smnyl_paid_on"] = last_paid.payment_date or False
            if att:
                vals.update({
                    "smnyl_attempt_no": att.attempt_no, "smnyl_attempt_status": att.attempt_status or False,
                    "smnyl_attempt_date": att.attempt_date, "smnyl_billing_status": att.billing_status or False,
                })
                if not current:
                    vals["smnyl_conduct"] = " / ".join(x for x in (att.conduct, att.subconduct) if x) or False
            period = receipts.filtered(lambda r: r.source == "periodo").sorted(
                lambda r: r.period_from or fields.Date.to_date("1900-01-01"), reverse=True)[:1]
            if period:
                vals.update({
                    "smnyl_annuity": period.annuity, "smnyl_period_from": period.period_from,
                    "smnyl_period_to": period.period_to, "smnyl_basic_premium": period.basic_premium,
                    "smnyl_additional_premium": period.additional_premium, "smnyl_paid_total": period.paid_total,
                })
            incomes = receipts.filtered(lambda r: r.source == "ingresos" and r.payment_date)
            last_income = incomes.sorted(lambda r: (r.payment_date, r.id), reverse=True)[:1]
            if last_income:
                vals.update({
                    "smnyl_income_date": last_income.payment_date, "smnyl_income_amount": last_income.amount,
                    "smnyl_income_udi": last_income.udi_amount, "smnyl_income_rate": last_income.exchange_rate,
                    "smnyl_paid_on": max(d for d in (policy.smnyl_paid_on, last_income.payment_date) if d),
                })
            policy.write(vals)

            # ingresos (flexibles) → cuotas pagadas y pago confirmado hasta el último ingreso
            paid_count += policy._smnyl_apply_incomes(incomes)

            # pagos → Cobranza
            for r in paid.filtered(lambda r: r.payment_date).sorted("due_date"):
                line = policy.installment_ids.filtered(
                    lambda l: l.state not in ("paid", "cancelled") and l.due_date
                    and abs((l.due_date - r.due_date).days) <= 5)[:1]
                if line:
                    line.write({"paid_amount": r.amount or line.amount,
                                "payment_date": r.payment_date, "payment_reference": r.receipt_number or False})
                    if line.state != "paid":
                        line.state = "paid"
                    paid_count += 1
            if last_paid and last_paid.due_date and (not policy.coll_paid_for or last_paid.due_date > policy.coll_paid_for):
                policy.write({"coll_paid_for": last_paid.due_date,
                              "coll_paid_on": last_paid.payment_date or fields.Date.context_today(self)})
                policy.message_post(body=_("Seguros Monterrey: recibo %(r)s del %(d)s cobrado el %(p)s.") % {
                    "r": last_paid.receipt_number or "", "d": last_paid.due_date.strftime("%d/%m/%Y"),
                    "p": last_paid.payment_date.strftime("%d/%m/%Y") if last_paid.payment_date else "—"})
                paid_count += 1 if not policy.installment_ids else 0
        return paid_count

    def _smnyl_apply_incomes(self, incomes):
        self.ensure_one()
        if not incomes:
            return 0
        count = 0
        for inc in incomes.sorted("payment_date"):
            line = self.installment_ids.filtered(
                lambda l: l.state not in ("paid", "cancelled") and l.due_date
                and -10 <= (inc.payment_date - l.due_date).days <= 31)[:1]
            if line:
                line.write({"paid_amount": inc.amount or line.amount, "payment_date": inc.payment_date})
                if line.state != "paid":
                    line.state = "paid"
                count += 1
        last = max(incomes.mapped("payment_date"))
        # sin cuotas: se adelanta el «pagado hasta» mientras el siguiente vencimiento esté cubierto por un ingreso
        guard = 0
        while guard < 24:
            guard += 1
            nxt = self.coll_next_date
            if not nxt or (nxt - last).days > 10 or (self.coll_paid_for and nxt <= self.coll_paid_for):
                break
            self.write({"coll_paid_for": nxt, "coll_paid_on": last})
            self.invalidate_recordset(["coll_next_date"])
            count += 1
        return count

    def _compute_coll_amount(self):
        super()._compute_coll_amount()
        for policy in self:
            if policy.smnyl_amount and policy.smnyl_due_date and policy.coll_next_date \
                    and abs((policy.smnyl_due_date - policy.coll_next_date).days) <= 5 \
                    and smnyl.norm(policy.smnyl_currency) in ("", "peso", "pesos", "mxn") \
                    and not smnyl.norm(policy.smnyl_status) == "cobrado":
                policy.coll_amount = policy.smnyl_amount
