# -*- coding: utf-8 -*-
"""Portal: filtrar pólizas por cualquier dato (con / sin correo, teléfono, ramo, estatus, fechas, prima…)."""

import csv
import io

from odoo import _, api, fields, models

YES_NO = [("si", "Con"), ("no", "Sin")]


class InsuranceTeamPortalPolicyFilter(models.AbstractModel):
    _inherit = "insurance.team.portal"

    @api.model
    def policy_filter_options(self):
        env = self.env
        Policy = env["insurance.policy"]
        sel = lambda f: Policy._fields[f]._description_selection(env) if f in Policy._fields else []
        cat = self.catalogs()
        return {
            "status": sel("portal_status"),
            "state": sel("state"),
            "ramos": cat["ramos"],
            "offers": cat["offers"],
            "companies": cat["companies"],
            "currencies": cat["currencies"],
            "premium_types": sel("premium_type"),
            "channels": sel("collection_channel"),
            "coll": sel("coll_status"),
            "renewal": sel("renewal_state"),
            "agents": env["insurance.agent"].sudo().search([]),
            "yes_no": YES_NO,
        }

    @api.model
    def _policy_filter_domain(self, f):
        domain = list(self._policy_visible_domain())
        q = " ".join((f.get("q") or "").split())
        if q:
            domain += ["|", "|", "|", ("name", "ilike", q), ("partner_id.name", "ilike", q),
                       ("insured_partner_id.name", "ilike", q), ("member_ids.name", "ilike", q)]
        for key, field in (("status", "portal_status"), ("state", "state"), ("premium_type", "premium_type"),
                           ("channel", "collection_channel"), ("coll", "coll_status"), ("renewal", "renewal_state")):
            if f.get(key):
                domain.append((field, "=", f[key]))
        for key, field in (("ramo", "policy_type_id"), ("offer", "offer_id"), ("company", "insurance_company_id"),
                           ("currency", "currency_id"), ("agent", "agent_id")):
            if self._int(f.get(key)):
                domain.append((field, "=", self._int(f[key])))
        if f.get("email") == "si":
            domain += [("partner_id.email", "!=", False), ("partner_id.email", "!=", "")]
        elif f.get("email") == "no":
            domain += ["|", ("partner_id.email", "=", False), ("partner_id.email", "=", "")]
        phone_fields = [x for x in ("phone", "mobile", "insurance_phone_office", "insurance_phone_home")
                        if x in self.env["res.partner"]._fields]
        if f.get("phone") == "si":
            domain += ["|"] * (len(phone_fields) - 1) + [("partner_id.%s" % x, "!=", False) for x in phone_fields]
        elif f.get("phone") == "no":
            domain += [("partner_id.%s" % x, "=", False) for x in phone_fields]
        if f.get("birthday") in ("si", "no") and "mx_birth_date" in self.env["res.partner"]._fields:
            domain.append(("partner_id.mx_birth_date", "!=" if f["birthday"] == "si" else "=", False))
        for key, field, op in (("end_from", "end_date", ">="), ("end_to", "end_date", "<="),
                               ("start_from", "coverage_start_date", ">="), ("start_to", "coverage_start_date", "<="),
                               ("emission_from", "emission_date", ">="), ("emission_to", "emission_date", "<=")):
            if f.get(key):
                try:
                    domain.append((field, op, fields.Date.to_date(f[key])))
                except ValueError:
                    pass
        if f.get("premium_min"):
            domain.append(("policy_amount", ">=", self._float(f["premium_min"])))
        if f.get("premium_max"):
            domain.append(("policy_amount", "<=", self._float(f["premium_max"])))
        return domain

    @api.model
    def policy_filter(self, f, limit=300):
        Policy = self.env["insurance.policy"].sudo()
        domain = self._policy_filter_domain(f)
        order = {"vence": "end_date, name", "prima": "policy_amount desc", "cliente": "partner_id, name"}.get(
            f.get("orden"), "name")
        total = Policy.search_count(domain)
        return Policy.search(domain, order=order, limit=limit), total

    @api.model
    def policy_filter_csv(self, f):
        policies, _total = self.policy_filter(f, limit=None)
        Policy = self.env["insurance.policy"]
        status = dict(Policy._fields["portal_status"]._description_selection(self.env))
        freq = dict(Policy._fields["premium_type"]._description_selection(self.env))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Póliza", "Estatus", "Ramo", "Producto", "Contratante", "Teléfono", "Correo", "Prima anual",
                    "Moneda", "Forma de pago", "Inicio vigencia", "Fin vigencia", "Agente"])
        for p in policies:
            w.writerow([p.name or "", status.get(p.portal_status, ""), p.policy_type_id.name or "",
                        p.offer_id.name or "", p.partner_id.name or "", p.partner_id._insurance_phone() or "",
                        p.partner_id.email or "", "%.2f" % (p.policy_amount or 0.0), p.currency_id.name or "",
                        freq.get(p.premium_type, ""),
                        p.coverage_start_date.strftime("%d/%m/%Y") if p.coverage_start_date else "",
                        p.end_date.strftime("%d/%m/%Y") if p.end_date else "", p.agent_id.name or ""])
        return "﻿" + buf.getvalue()
