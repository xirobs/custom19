# -*- coding: utf-8 -*-
"""Pólizas de primer año: productividad, cobranza y proyección de la cartera emitida en los últimos 13 meses.

Todo se calcula en vivo con los mismos datos que usan Cobranza (pagos confirmados y recibos) y la
importación del portal de la aseguradora (estatus En vigor / Vigor prorrogado / Anulado), así que no
hay nada que sincronizar a mano: lo que cambia allá se ve aquí.

Recibos del primer año: se toman los recibos (cuotas) de la póliza si existen; si no, se arman con la
forma de pago (mensual, trimestral, semestral o anual) desde el inicio de vigencia y se consideran
pagados hasta el último pago confirmado en Cobranza.
"""

from collections import OrderedDict
from datetime import date

from dateutil.relativedelta import relativedelta

from odoo import _, api, models

from .insurance_policy import PREMIUM_PERIODS
from .insurance_team_stats import MONTHS, MONTHS_SHORT

SECTIONS = OrderedDict([
    ("gmm", "Gastos Médicos Mayores"),
    ("vida", "Vida"),
])
LIGHTS = OrderedDict([
    ("green", ("Al corriente", "🟢")),
    ("yellow", ("Pago próximo a vencer", "🟡")),
    ("orange", ("Pagos o aportaciones atrasadas", "🟠")),
    ("red", ("Anulada, cancelada o fuera de vigor", "🔴")),
    ("blue", ("Vigor prorrogado", "🔵")),
])
KPI_FILTERS = OrderedDict([
    ("emitidas", "Emitidas"),
    ("pagadas", "Emitidas y pagadas"),
    ("primer_pago", "Pendientes de primer pago"),
    ("vigor", "En vigor"),
    ("atrasadas", "Con pagos atrasados"),
    ("anuladas", "Anuladas"),
    ("prorrogadas", "Vigor prorrogado"),
    ("rehab", "En rehabilitación"),
    ("sin_pagos", "Sin pagos registrados"),
])


class InsuranceTeamPortalFirstYear(models.AbstractModel):
    _inherit = "insurance.team.portal"

    # ------------------------------------------------------------------ clasificación
    @api.model
    def _fy_roots(self):
        ref = self.env.ref
        return {
            "gmm": ref("insurance_management.coll_gmm", raise_if_not_found=False),
            "vt": ref("insurance_management.coll_vt", raise_if_not_found=False),
            "vu": ref("insurance_management.coll_vu", raise_if_not_found=False),
        }

    @api.model
    def _fy_class(self, policy, roots):
        """('gmm'|'vida', 'tradicional'|'universal'|'', producto) o None si no es GMM ni Vida."""
        node = policy.coll_node_id
        path = [int(x) for x in (node.parent_path or "").split("/") if x] if node else []
        Node = self.env["insurance.collection.node"].sudo()
        root_id = path[0] if path else False
        if roots["gmm"] and root_id == roots["gmm"].id:
            product = Node.browse(path[1]).name if len(path) > 1 else node.name
            return "gmm", "", product
        if roots["vu"] and root_id == roots["vu"].id:
            return "vida", "universal", node.name if len(path) > 1 else _("Universal (sin producto)")
        if roots["vt"] and root_id == roots["vt"].id:
            return "vida", "tradicional", node.name if len(path) > 1 else _("Tradicional (sin producto)")
        branch = policy._coll_branch()
        text = (policy.coll_product_text or policy.offer_id.name or "").lower()
        if branch == "medical":
            return "gmm", "", policy.coll_product_text or _("Gastos Médicos (sin producto)")
        if branch == "life":
            universal = any(k in text for k in ("imagina", "realiza", "mío", "mio "))
            return "vida", "universal" if universal else "tradicional", policy.coll_product_text or _("Vida (sin producto)")
        return None

    # ------------------------------------------------------------------ recibos
    @api.model
    def _fy_receipts(self, policy, company_amount):
        """Recibos del primer año de la póliza: [(fecha, importe_en_moneda_empresa, pagado, fecha_pago)]."""
        months = PREMIUM_PERIODS.get(policy.premium_type, 1)
        count = max(1, 12 // months)
        start = policy.coverage_start_date or policy.emission_date
        lines = policy.installment_ids.filtered(lambda l: l.state != "cancelled" and l.due_date).sorted("due_date")
        receipts = []
        if lines:
            for line in lines[:count]:
                receipts.append((line.due_date, company_amount(line.amount, line.due_date),
                                 line.state == "paid" or bool(policy.coll_paid_for and line.due_date <= policy.coll_paid_for),
                                 line.payment_date))
            return receipts
        if not start:
            return receipts
        amount = policy.installment_amount or (policy.policy_amount / count if policy.policy_amount else 0.0)
        for k in range(count):
            due = policy._coll_adjust_day(start + relativedelta(months=months * k))
            paid = bool(policy.coll_paid_for and due <= policy.coll_paid_for)
            receipts.append((due, company_amount(amount, due), paid, policy.coll_paid_on if paid else False))
        return receipts

    # ------------------------------------------------------------------ cálculo principal
    @api.model
    def _fy_book_domain(self, scope):
        owners = self._owner_ids(scope)
        if owners is None:
            return []
        if scope == "all":
            # equipo / empresa: también las pólizas importadas cuyo asesor no tiene usuario
            return ["|", ("agent_id.user_id", "in", owners), ("agent_id.user_id", "=", False)]
        return [("agent_id.user_id", "in", owners)]

    @api.model
    def firstyear(self, scope="all", section="gmm", period=None, mode="acum", product=None, light=None, kpi=None):
        self._check("messages")
        env = self.env
        today = self.today()
        start, end = self._stats_period(period)  # mes consultado
        window_start = start - relativedelta(months=12)  # 13 meses de emisión: el consultado y los 12 anteriores
        section = section if section in SECTIONS else "gmm"
        company = env.company
        currency = company.currency_id
        notice_days = env["insurance.policy"]._coll_days()

        Policy = env["insurance.policy"].sudo()
        policies = Policy.search(self._fy_book_domain(scope) + [
            ("emission_date", ">=", window_start), ("emission_date", "<", end),
            ("state", "in", ["confirmed", "expired", "done", "cancelled"]),
        ], order="emission_date desc, id desc")
        rehab_policy_ids = set(env["insurance.procedure"].sudo().search([
            ("is_rehab", "=", True), ("state", "not in", ["done", "cancelled"]), ("policy_id", "in", policies.ids),
        ]).mapped("policy_id").ids)
        roots = self._fy_roots()

        rows = []
        for pol in policies:
            cls = self._fy_class(pol, roots)
            if not cls or cls[0] != section:
                continue
            kind, family, prod = cls

            def to_company(amount, day, pol=pol):
                if not amount:
                    return 0.0
                if pol.currency_id and pol.currency_id != currency:
                    return pol.currency_id._convert(amount, currency, company, day or today)
                return amount
            receipts = self._fy_receipts(pol, to_company)
            # prima anual emitida; si la póliza no la trae (p. ej. importada), la suma de sus recibos del año
            annual = to_company(pol.policy_amount, pol.emission_date) or sum(r[1] for r in receipts)
            paid_amount = sum(r[1] for r in receipts if r[2])
            overdue = [r for r in receipts if not r[2] and r[0] < today]
            pending_amount = sum(r[1] for r in overdue)
            month_receipts = [r for r in receipts if start <= r[0] < end]
            next_unpaid = next((r for r in receipts if not r[2] and r[0] >= today), None)
            first_paid = bool(receipts and receipts[0][2])
            cancelled = pol.portal_status == "cancelled" or pol.state == "cancelled"
            if cancelled:
                color = "red"
            elif pol.portal_status == "extended":
                color = "blue"
            elif overdue:
                color = "orange"
            elif next_unpaid and (next_unpaid[0] - today).days <= notice_days:
                color = "yellow"
            else:
                color = "green"
            rows.append({
                "policy": pol,
                "family": family,
                "product": prod,
                "emission": pol.emission_date,
                "emission_key": pol.emission_date.strftime("%Y-%m"),
                "annual": annual,
                "paid": paid_amount,
                "pending": pending_amount,
                "overdue_count": len(overdue),
                "month_due": sum(r[1] for r in month_receipts),
                "month_paid": sum(r[1] for r in month_receipts if r[2]),
                "first_paid": first_paid,
                "no_payments": not any(r[2] for r in receipts),
                "next_due": next_unpaid[0] if next_unpaid else False,
                "receipts": len(receipts),
                "receipts_paid": sum(1 for r in receipts if r[2]),
                "color": color,
                "cancelled": cancelled,
                "extended": pol.portal_status == "extended",
                "in_force": not cancelled,
                "rehab": pol.id in rehab_policy_ids,
            })

        # ---------------- filtros
        products = sorted({r["product"] for r in rows})
        families = sorted({r["family"] for r in rows if r["family"]})
        base = rows
        if product:
            base = [r for r in base if r["product"] == product or r["family"] == product]
        in_month = [r for r in base if start <= r["emission"] < end]
        scope_rows = in_month if mode == "mes" else base

        def kpis(items):
            return {
                "emitidas": len(items),
                "pagadas": sum(1 for r in items if r["first_paid"]),
                "primer_pago": sum(1 for r in items if not r["first_paid"] and not r["cancelled"]),
                "vigor": sum(1 for r in items if r["in_force"] and not r["extended"]),
                "atrasadas": sum(1 for r in items if r["overdue_count"] and not r["cancelled"]),
                "anuladas": sum(1 for r in items if r["cancelled"]),
                "prorrogadas": sum(1 for r in items if r["extended"]),
                "rehab": sum(1 for r in items if r["rehab"]),
                "sin_pagos": sum(1 for r in items if r["no_payments"]),
                "prima_emitida": sum(r["annual"] for r in items),
                "prima_pagada": sum(r["paid"] for r in items),
                "prima_pendiente": sum(r["pending"] for r in items if not r["cancelled"]),
            }
        k = kpis(scope_rows)
        projected = sum(r["month_due"] for r in base if not r["cancelled"])
        collected = sum(r["month_paid"] for r in base if not r["cancelled"])
        k.update({
            "proyectada": projected,
            "cobrada_mes": collected,
            "falta_mes": max(0.0, projected - collected),
            "cumplimiento": int(round(collected * 100.0 / projected)) if projected else None,
            "cumplimiento_acum": int(round(k["prima_pagada"] * 100.0 / (k["prima_pagada"] + k["prima_pendiente"])))
            if (k["prima_pagada"] + k["prima_pendiente"]) else None,
        })
        light_counts = OrderedDict((c, sum(1 for r in scope_rows if r["color"] == c)) for c in LIGHTS)

        # ---------------- 13 meses
        months = []
        for i in range(12, -1, -1):
            m0 = start - relativedelta(months=i)
            key = m0.strftime("%Y-%m")
            items = [r for r in base if r["emission_key"] == key]
            months.append({
                "key": key,
                "label": "%s %s" % (MONTHS_SHORT[m0.month - 1], str(m0.year)[2:]),
                "emitidas": len(items),
                "pagadas": sum(1 for r in items if r["first_paid"]),
                "prima_emitida": sum(r["annual"] for r in items),
                "prima_pagada": sum(r["paid"] for r in items),
                "proyectada": sum(r["month_due"] for r in items if not r["cancelled"]),
                "cobrada": sum(r["month_paid"] for r in items if not r["cancelled"]),
                "current": key == start.strftime("%Y-%m"),
            })
        top_count = max([m["emitidas"] for m in months] + [1])
        top_money = max([max(m["prima_emitida"], m["prima_pagada"]) for m in months] + [1])
        for m in months:
            m["h_em"] = int(round(m["emitidas"] * 100.0 / top_count))
            m["h_pa"] = int(round(m["pagadas"] * 100.0 / top_count))
            m["h_pe"] = int(round(m["prima_emitida"] * 100.0 / top_money))
            m["h_pp"] = int(round(m["prima_pagada"] * 100.0 / top_money))
            m["falta"] = max(0.0, m["proyectada"] - m["cobrada"])

        # ---------------- por producto
        by_product = OrderedDict()
        for r in scope_rows:
            p = by_product.setdefault(r["product"], {"product": r["product"], "family": r["family"], "count": 0,
                                                     "paid_count": 0, "annual": 0.0, "paid": 0.0, "pending": 0.0,
                                                     "late": 0})
            p["count"] += 1
            p["paid_count"] += 1 if r["first_paid"] else 0
            p["annual"] += r["annual"]
            p["paid"] += r["paid"]
            p["pending"] += r["pending"] if not r["cancelled"] else 0.0
            p["late"] += 1 if r["overdue_count"] and not r["cancelled"] else 0
        product_rows = sorted(by_product.values(), key=lambda x: (x["family"], -x["annual"]))

        # ---------------- detalle (pólizas que integran el indicador)
        detail = scope_rows
        if light:
            detail = [r for r in detail if r["color"] == light]
        if kpi:
            tests = {
                "pagadas": lambda r: r["first_paid"],
                "primer_pago": lambda r: not r["first_paid"] and not r["cancelled"],
                "vigor": lambda r: r["in_force"] and not r["extended"],
                "atrasadas": lambda r: r["overdue_count"] and not r["cancelled"],
                "anuladas": lambda r: r["cancelled"],
                "prorrogadas": lambda r: r["extended"],
                "rehab": lambda r: r["rehab"],
                "sin_pagos": lambda r: r["no_payments"],
                "proyectada": lambda r: r["month_due"] and not r["cancelled"],
            }
            if kpi in tests:
                detail = [r for r in detail if tests[kpi](r)] if kpi != "proyectada" else \
                    [r for r in base if tests[kpi](r)]

        freq = dict(Policy._fields["premium_type"]._description_selection(env))
        return {
            "section": section,
            "section_label": SECTIONS[section],
            "start": start,
            "period_label": "%s %s" % (MONTHS[start.month - 1], start.year),
            "window_label": "%s %s – %s %s" % (MONTHS_SHORT[window_start.month - 1], window_start.year,
                                               MONTHS_SHORT[start.month - 1], start.year),
            "prev_period": (start - relativedelta(months=1)).strftime("%Y-%m"),
            "next_period": (start + relativedelta(months=1)).strftime("%Y-%m") if end <= today.replace(day=1) else False,
            "mode": mode,
            "product": product or "",
            "products": products,
            "families": families,
            "light": light or "",
            "kpi": kpi or "",
            "k": k,
            "lights": LIGHTS,
            "light_counts": light_counts,
            "months": months,
            "product_rows": product_rows,
            "detail": detail[:400],
            "detail_total": len(detail),
            "kpi_labels": KPI_FILTERS,
            "freq": freq,
            "currency": currency,
            "today": today,
        }
