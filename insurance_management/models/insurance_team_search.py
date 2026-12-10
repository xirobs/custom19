# -*- coding: utf-8 -*-
"""Búsqueda en el portal del equipo (por número de póliza o nombre) y ficha completa de la póliza."""

from odoo import _, api, models
from odoo.exceptions import MissingError

SEARCH_BLOCKS = ("portfolio", "crm", "emission", "collection", "anniversary", "renewal", "procedure", "claim", "hospital")
GLOBAL_BLOCKS = ("collection", "renewal", "anniversary")  # quien los tiene ve todas las pólizas


class InsuranceTeamPortalSearch(models.AbstractModel):
    _inherit = "insurance.team.portal"

    # ------------------------------------------------------------------ alcance
    @api.model
    def _policy_visible_domain(self):
        user = self._user()
        if self.sees_all() or any(user._ins_portal_can(b) for b in GLOBAL_BLOCKS):
            return []
        return self._fy_book_domain("all")

    @staticmethod
    def _or(domains):
        domains = [d for d in domains if d]
        if not domains:
            return []
        out = ["|"] * (len(domains) - 1)
        for d in domains:
            out += d
        return out

    @staticmethod
    def _clean_q(q):
        return " ".join((q or "").split())[:80]

    # ------------------------------------------------------------------ búsqueda
    @api.model
    def search_all(self, q, block=None):
        q = self._clean_q(q)
        res = {"q": q, "policies": [], "procedures": [], "claims": [], "leads": [], "emissions": [], "total": 0}
        if len(q) < 2:
            return res
        env = self.env
        user = self._user()
        Policy = env["insurance.policy"].sudo()
        text = [[(f, "ilike", q)] for f in ("name", "partner_id.name", "insured_partner_id.name", "member_ids.name",
                                            "partner_id.email", "partner_id.phone")]
        res["policies"] = Policy.search(self._policy_visible_domain() + self._or(text), limit=60,
                                        order="portal_status, emission_date desc, id desc")
        if user._ins_portal_can("procedure") or user._ins_portal_can("rehab"):
            dom = [("is_rehab", "=", True)]
            if user._ins_portal_can("procedure"):
                mine = self._mine_domain("procedure", "all")
                dom = ["|", ("is_rehab", "=", True)] + mine if mine else []
            ptext = [[(f, "ilike", q)] for f in ("policy_number", "partner_id.name", "insured_name", "name", "title")]
            res["procedures"] = env["insurance.procedure"].sudo().search(dom + self._or(ptext), limit=40)
        if user._ins_portal_can("claim"):
            ctext = [[(f, "ilike", q)] for f in ("policy_id.name", "partner_id.name", "member_id.name", "name", "title",
                                                 "diagnosis", "provider_name")]
            res["claims"] = env["insurance.claim"].sudo().search(self._mine_domain("claim", "all") + self._or(ctext),
                                                                 limit=40)
        if user._ins_portal_can("crm"):
            ltext = [[(f, "ilike", q)] for f in ("name", "contact_name", "partner_id.name", "phone", "email_from",
                                                 "insurance_policy_id.name")]
            res["leads"] = env["crm.lead"].sudo().with_context(active_test=False).search(
                self._mine_domain("crm", "all") + self._or(ltext), limit=40)
        if user._ins_portal_can("emission"):
            etext = [[(f, "ilike", q)] for f in ("name", "partner_id.name", "insured_partner_id.name")]
            res["emissions"] = Policy.search(self._mine_domain("emission", "all") + [
                ("emission_stage", "not in", [False, "delivered"])] + self._or(etext), limit=40)
        res["total"] = sum(len(res[k]) for k in ("policies", "procedures", "claims", "leads", "emissions"))
        return res

    # ------------------------------------------------------------------ ficha completa
    @api.model
    def policy_360(self, policy_id):
        Policy = self.env["insurance.policy"].sudo()
        policy = Policy.search([("id", "=", int(policy_id))] + self._policy_visible_domain(), limit=1)
        if not policy:
            raise MissingError(_("La póliza no existe o no está en tu cartera."))
        env = self.env
        user = self._user()
        partner = policy.partner_id
        data = {"policy": policy}
        data["procedures"] = env["insurance.procedure"].sudo().search(
            [("policy_id", "=", policy.id)], order="create_date desc")
        data["claims"] = env["insurance.claim"].sudo().search([("policy_id", "=", policy.id)], order="occurrence_date desc")
        data["leads"] = env["crm.lead"].sudo().with_context(active_test=False).search(
            ["|", ("insurance_policy_id", "=", policy.id), ("partner_id", "=", partner.id)] if partner else
            [("insurance_policy_id", "=", policy.id)], order="create_date desc", limit=20)
        data["notices"] = env["insurance.collection.notice"].sudo().search(
            [("policy_id", "=", policy.id)], order="due_date desc", limit=12)
        data["other_policies"] = Policy.search(
            [("partner_id", "=", partner.id), ("id", "!=", policy.id)] + self._policy_visible_domain(), limit=20) \
            if partner else Policy.browse()
        data["files"] = env["ir.attachment"].sudo().search(
            [("res_model", "=", "insurance.policy"), ("res_id", "=", policy.id)], order="create_date desc", limit=30)
        data["can"] = {b: user._ins_portal_can(b) for b in SEARCH_BLOCKS + ("rehab",) if b != "hospital"}
        # contrato (carátula) vigente y anteriores, y cadena de renovaciones
        doc = policy.caratula_document_id.sudo()
        data["contracts"] = doc.attachment_ids.sorted(lambda a: (a.create_date, a.id), reverse=True) if doc else env["ir.attachment"]
        chain_prev, cur = [], policy.origin_policy_id
        while cur and len(chain_prev) < 10:
            chain_prev.append(cur)
            cur = cur.origin_policy_id
        chain_next, cur = [], policy.renewal_policy_ids.sorted("id", reverse=True)[:1]
        while cur and len(chain_next) < 10:
            chain_next.append(cur)
            cur = cur.renewal_policy_ids.sorted("id", reverse=True)[:1]
        data["renewed_to"] = chain_next[-1] if chain_next else Policy.browse()
        data["renewal_chain"] = list(reversed(chain_prev)) + [policy] + chain_next
        return data
