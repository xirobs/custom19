# -*- coding: utf-8 -*-
"""Estadísticas del portal del equipo: metas, logros del mes, movimientos, ranking y tendencia.

Respeta el mismo alcance que los tableros: lo de todo el equipo / la empresa, o solo lo propio.
"""

from datetime import date, datetime, time

from dateutil.relativedelta import relativedelta

from odoo import _, api, models

MONTHS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre",
          "Octubre", "Noviembre", "Diciembre"]
MONTHS_SHORT = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]


class InsuranceTeamPortalStats(models.AbstractModel):
    _inherit = "insurance.team.portal"

    # ------------------------------------------------------------------ utilidades
    @api.model
    def _stats_period(self, period=None):
        today = self.today()
        start = today.replace(day=1)
        if period:
            try:
                year, month = (int(x) for x in str(period).split("-")[:2])
                start = date(year, month, 1)
            except (TypeError, ValueError):
                pass
        if start > today.replace(day=1):
            start = today.replace(day=1)
        end = start + relativedelta(months=1)
        return start, end

    @staticmethod
    def _dt(day):
        return datetime.combine(day, time.min)

    @api.model
    def _to_company(self, amount, currency, day):
        company = self.env.company
        if not amount or not currency or currency == company.currency_id:
            return amount or 0.0
        return currency._convert(amount, company.currency_id, company, day or fields_today(self))

    @api.model
    def _stats_users(self, owners):
        Users = self.env["res.users"].sudo().with_context(active_test=False)
        if owners is not None:
            return Users.browse(owners)
        flags = ["|"] * 7 + [("ins_portal_%s" % b, "=", True) for b in
                             ("portfolio", "emission", "procedure", "claim", "collection", "crm", "renewal", "anniversary")]
        group = self.env.ref("insurance_management.group_insurance_user", raise_if_not_found=False)
        users = Users.search(flags)
        if group:
            users |= Users.search([("share", "=", False), ("all_group_ids", "in", group.ids), ("active", "=", True)])
        return users - self.env.ref("base.user_root") - self.env.ref("base.public_user", raise_if_not_found=False)

    @api.model
    def _goal_sum(self, agents, year, month, field, team=False):
        """Meta del periodo: de la agencia (equipo completo) o la suma de las metas de cada asesor."""
        Goal = self.env["insurance.goal"].sudo()
        if team:
            value = Goal._get_target(year, month, field)
            if value:
                return value
        total = 0.0
        for agent in agents:
            domain = [("agent_id", "=", agent.id), ("year", "=", year)]
            goal = Goal.search(domain + [("month", "=", str(month))], limit=1)
            if goal:
                total += goal[field] or 0.0
            else:
                annual = Goal.search(domain + [("month", "=", False)], limit=1)
                total += (annual[field] or 0.0) / 12.0 if annual else 0.0
        return total

    # ------------------------------------------------------------------ datos
    @api.model
    def _stats_counts(self, owners, start, end, agent=None):
        """Números del periodo para un conjunto de usuarios (None = todos).

        Con ``agent`` (asesor sin usuario, por ejemplo de pólizas importadas) cuenta sus pólizas y comisiones;
        lo demás (CRM, trámites, actividades) queda en cero porque eso se registra por usuario.
        """
        env = self.env
        d0, d1 = self._dt(start), self._dt(end)
        if agent is not None:
            owners = [0]

        def own(field):
            if agent is not None and field == "agent_id.user_id":
                return [("agent_id", "=", agent.id)]
            return [] if owners is None else [(field, "in", owners)]

        Policy = env["insurance.policy"].sudo()
        policies = Policy.search(own("agent_id.user_id") + [
            ("emission_date", ">=", start), ("emission_date", "<", end), ("state", "!=", "cancelled")])
        premium = sum(self._to_company(p.policy_amount, p.currency_id, p.emission_date) for p in policies)
        partners = policies.mapped("partner_id")
        older = Policy.search([("partner_id", "in", partners.ids), ("emission_date", "<", start)]).mapped("partner_id")
        new_customers = partners - older

        Commission = env["insurance.commission"].sudo()
        commissions = sum(Commission.search(own("agent_id.user_id") + [
            ("date", ">=", start), ("date", "<", end), ("state", "!=", "cancelled")]).mapped("amount_company"))

        Lead = env["crm.lead"].sudo().with_context(active_test=False)
        lead_own = [] if owners is None else ["|", ("team_user_id", "in", owners), ("user_id", "in", owners)]
        lead_base = [("is_insurance_opportunity", "=", True), ("type", "=", "opportunity")] + lead_own
        leads_new = Lead.search_count(lead_base + [("create_date", ">=", d0), ("create_date", "<", d1)])
        leads_won = Lead.search_count(lead_base + [("won_status", "=", "won"), ("date_closed", ">=", d0), ("date_closed", "<", d1)])
        leads_lost = Lead.search_count(lead_base + [("won_status", "=", "lost"), ("date_closed", ">=", d0), ("date_closed", "<", d1)])

        Proc = env["insurance.procedure"].sudo()
        proc_new = Proc.search_count(own("user_id") + [("create_date", ">=", d0), ("create_date", "<", d1)])
        proc_done = Proc.search_count(own("user_id") + [("state", "=", "done"), ("date_done", ">=", start), ("date_done", "<", end)])
        proc_open = Proc.search_count(own("user_id") + [("state", "not in", ["done", "cancelled"])])

        Claim = env["insurance.claim"].sudo()
        claims_new = Claim.search(own("team_user_id") + [("create_date", ">=", d0), ("create_date", "<", d1)])
        claims_open = Claim.search_count(own("team_user_id") + [("state", "in", ["draft", "documents", "review", "authorized"])])

        Task = env["insurance.task"].sudo()
        tasks_done = Task.search_count(own("user_id") + [("state", "=", "done"), ("date_done", ">=", start), ("date_done", "<", end)])

        Emission = Policy.search(own("team_user_id") + [("emission_stage", "not in", [False, "delivered"]),
                                                        ("state", "!=", "cancelled")])
        return {
            "policies": len(policies),
            "premium": premium,
            "new_customers": len(new_customers),
            "commissions": commissions,
            "leads_new": leads_new,
            "leads_won": leads_won,
            "leads_lost": leads_lost,
            "win_rate": int(round(leads_won * 100.0 / (leads_won + leads_lost))) if (leads_won + leads_lost) else None,
            "proc_new": proc_new,
            "proc_done": proc_done,
            "proc_open": proc_open,
            "claims_new": len(claims_new),
            "hosp_new": len(claims_new.filtered(lambda c: c.claim_type_id.code == "PD")),
            "claims_open": claims_open,
            "tasks_done": tasks_done,
            "emission_open": len(Emission),
        }

    @api.model
    def stats(self, scope="all", period=None):
        start, end = self._stats_period(period)
        owners = self._owner_ids(scope)
        env = self.env
        currency = env.company.currency_id
        data = self._stats_counts(owners, start, end)
        prev = self._stats_counts(owners, start - relativedelta(months=1), start)

        # metas
        agents = env["insurance.agent"].sudo().search([] if owners is None else [("user_id", "in", owners)])
        team = scope == "all" and self.can_see_team()
        goals = []
        for key, field, label, money in [
            ("premium", "premium_target", _("Prima vendida"), True),
            ("policies", "new_policies_target", _("Pólizas nuevas"), False),
            ("new_customers", "new_customers_target", _("Clientes nuevos"), False),
            ("commissions", "income_target", _("Ingresos por comisiones"), True),
        ]:
            target = self._goal_sum(agents, start.year, start.month, field, team=team)
            value = data[key]
            goals.append({
                "label": label, "value": value, "target": target, "money": money,
                "pct": int(round(value * 100.0 / target)) if target else None,
            })

        # cobranza del mes (pagos confirmados)
        Policy = env["insurance.policy"].sudo()
        paid_policies = Policy.search([("coll_paid_on", ">=", start), ("coll_paid_on", "<", end)])
        Inst = env["insurance.installment"].sudo()
        paid_lines = Inst.search([("payment_date", ">=", start), ("payment_date", "<", end), ("state", "=", "paid")])
        paid_count = len(paid_policies | paid_lines.mapped("policy_id"))
        paid_amount = sum(self._to_company(line.amount, line.currency_id, line.payment_date) for line in paid_lines)
        coll_pending = Policy.search_count(Policy._coll_domain() + [("coll_status", "in", ["overdue", "urgent", "month"])])
        renewals = Policy.search([("end_date", ">=", start), ("end_date", "<", end)])

        movements = [
            {"icon": "fa-handshake-o", "tone": "blue", "title": _("CRM"), "rows": [
                (_("Prospectos nuevos"), data["leads_new"], prev["leads_new"]),
                (_("Ganados"), data["leads_won"], prev["leads_won"]),
                (_("Perdidos"), data["leads_lost"], prev["leads_lost"]),
            ], "foot": (_("Tasa de cierre: %s%%") % data["win_rate"]) if data["win_rate"] is not None else ""},
            {"icon": "fa-pencil-square-o", "tone": "blue", "title": _("Emisiones"), "rows": [
                (_("Pólizas emitidas"), data["policies"], prev["policies"]),
                (_("Clientes nuevos"), data["new_customers"], prev["new_customers"]),
                (_("En proceso ahora"), data["emission_open"], None),
            ], "foot": _("Prima: %s") % self.money(data["premium"], currency)},
            {"icon": "fa-money", "tone": "orange", "title": _("Cobranza"), "rows": [
                (_("Pólizas con pago confirmado"), paid_count, None),
                (_("Pendientes ahora"), coll_pending, None),
            ], "foot": _("Cobrado en recibos: %s") % self.money(paid_amount, currency) if paid_amount else ""},
            {"icon": "fa-refresh", "tone": "orange", "title": _("Renovaciones del mes"), "rows": [
                (_("Vencen este mes"), len(renewals), None),
                (_("Renovadas"), len(renewals.filtered(lambda p: p.renewal_state == "renewed")), None),
                (_("Perdidas"), len(renewals.filtered(lambda p: p.renewal_state == "lost")), None),
            ], "foot": ""},
            {"icon": "fa-clipboard", "tone": "green", "title": _("Trámites"), "rows": [
                (_("Registrados"), data["proc_new"], prev["proc_new"]),
                (_("Terminados"), data["proc_done"], prev["proc_done"]),
                (_("Abiertos ahora"), data["proc_open"], None),
            ], "foot": ""},
            {"icon": "fa-ambulance", "tone": "green", "title": _("Siniestros y hospitalizaciones"), "rows": [
                (_("Siniestros registrados"), data["claims_new"], prev["claims_new"]),
                (_("Hospitalizaciones / programaciones"), data["hosp_new"], prev["hosp_new"]),
                (_("En curso ahora"), data["claims_open"], None),
            ], "foot": ""},
        ]

        # ranking por asesor (solo en vista de equipo)
        # Se listan todos: usuarios del equipo y asesores de las pólizas aunque no tengan usuario vinculado.
        ranking = []
        if scope == "all" and self.can_see_team():
            users = self._stats_users(owners)
            Agent = env["insurance.agent"].sudo()
            linked = Agent.search([("user_id", "in", users.ids)])
            for user in users:
                row = self._stats_counts([user.id], start, end)
                agent = linked.filtered(lambda a, u=user: a.user_id == u)[:1]
                active = Policy.search_count([("state", "=", "confirmed"), ("agent_id.user_id", "=", user.id)])
                busy = active or any(row[k] for k in ("policies", "leads_new", "leads_won", "proc_new", "proc_done",
                                                       "claims_new", "tasks_done", "commissions"))
                if not busy and not agent and not user.ins_portal_access:
                    continue  # usuario interno sin cartera ni movimientos (p. ej. el administrador)
                ranking.append({"name": agent.name or user.name, "user": user, "linked": True, "active": active, **row})
            for agent in Agent.search([("user_id", "=", False)]):
                row = self._stats_counts(None, start, end, agent=agent)
                active = Policy.search_count([("agent_id", "=", agent.id), ("state", "=", "confirmed")])
                if row["policies"] or active:
                    ranking.append({"name": agent.name, "user": False, "linked": False, "active": active, **row})
            for r in ranking:
                r["score"] = r["policies"] * 5 + r["leads_won"] * 3 + r["proc_done"] + r["tasks_done"] + r["leads_new"]
            ranking.sort(key=lambda r: (-r["premium"], -r["score"], -r["active"], r["name"] or ""))

        # tendencia 6 meses
        trend = []
        for i in range(5, -1, -1):
            m0 = start - relativedelta(months=i)
            m1 = m0 + relativedelta(months=1)
            pols = Policy.search(([] if owners is None else [("agent_id.user_id", "in", owners)]) + [
                ("emission_date", ">=", m0), ("emission_date", "<", m1), ("state", "!=", "cancelled")])
            trend.append({
                "label": "%s %s" % (MONTHS_SHORT[m0.month - 1], str(m0.year)[2:]),
                "policies": len(pols),
                "premium": sum(self._to_company(p.policy_amount, p.currency_id, p.emission_date) for p in pols),
                "current": m0 == start,
            })
        top = max([t["premium"] for t in trend] + [1])
        for t in trend:
            t["height"] = max(4, int(round(t["premium"] * 100.0 / top))) if t["premium"] else 2

        today = self.today()
        days_total = (end - start).days
        days_gone = min(days_total, (today - start).days + 1) if start <= today < end else days_total
        return {
            "start": start,
            "period_label": "%s %s" % (MONTHS[start.month - 1], start.year),
            "prev_period": (start - relativedelta(months=1)).strftime("%Y-%m"),
            "next_period": (start + relativedelta(months=1)).strftime("%Y-%m") if end <= today.replace(day=1) else False,
            "is_current": start == today.replace(day=1),
            "month_pct": int(round(days_gone * 100.0 / days_total)),
            "data": data,
            "prev": prev,
            "goals": goals,
            "movements": movements,
            "ranking": ranking,
            "trend": trend,
            "currency": currency,
        }


def fields_today(record):
    from odoo import fields
    return fields.Date.context_today(record)
