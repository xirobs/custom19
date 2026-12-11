# -*- coding: utf-8 -*-
"""Funciones del equipo (asistentes del agente): emisiones, trámites, siniestros, cobranza y CRM.

Cada asunto puede asignarse a una persona del equipo (``team_user_id``); esa persona
lo trabaja desde el portal del equipo (/equipo) aunque sea usuario de portal.
"""

from dateutil.relativedelta import relativedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

EMISSION_STAGES = [
    ("request", "Solicitud"),
    ("documents", "Requisitos"),
    ("submitted", "En aseguradora"),
    ("issued", "Emitida"),
    ("delivered", "Entregada"),
]
DELIVERY_METHODS = [
    ("hand", "En persona"),
    ("email", "Correo"),
    ("whatsapp", "WhatsApp"),
    ("courier", "Mensajería"),
]
PROCEDURE_STATES = [
    ("new", "Nuevo"),
    ("in_progress", "Recabación de información"),
    ("insurer", "En aseguradora"),
    ("done", "Terminado"),
    ("cancelled", "Cancelado"),
]
PORTAL_BLOCKS = ("portfolio", "emission", "procedure", "claim", "collection", "crm", "renewal", "anniversary")


class InsuranceTeamAssignMixin(models.AbstractModel):
    """Al asignar un asunto a alguien del equipo, esa persona lo sigue y recibe avisos."""

    _name = "insurance.team.assign.mixin"
    _description = "Asignación al equipo de seguros"

    team_user_id = fields.Many2one(
        "res.users",
        string="Asignado a (equipo)",
        tracking=True,
        index=True,
        help="Persona del equipo que trabaja este asunto desde el portal del equipo.",
    )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # mail.thread suscribe al usuario que crea (si es interno) DESPUÉS de este paso y sin revisar
        # si ya sigue el registro; suscribirlo aquí también duplicaba al seguidor
        # («un contacto no puede seguir dos veces un mismo tema»).
        user = self.env.user
        mail_adds_creator = (not self.env.context.get("mail_create_nosubscribe")
                             and not self.env.context.get("tracking_disable")
                             and user.active and not user.share)
        records._team_subscribe(skip_user=user if mail_adds_creator else None)
        return records

    def write(self, vals):
        res = super().write(vals)
        if vals.get("team_user_id"):
            self._team_subscribe()
        return res

    def _team_subscribe(self, skip_user=None):
        for record in self.filtered("team_user_id"):
            if not hasattr(record, "message_subscribe") or record.team_user_id == skip_user:
                continue
            record.sudo().message_subscribe(partner_ids=record.team_user_id.partner_id.ids)


class ResUsers(models.Model):
    _inherit = "res.users"

    ins_portal_portfolio = fields.Boolean(
        string="Portal: mi cartera (asesor)",
        help="El asesor ve sus clientes y pólizas, renovaciones, cobranza de sus clientes, comisiones y meta.",
    )
    ins_agent_ids = fields.One2many("insurance.agent", "user_id", string="Asesor vinculado")
    ins_portal_emission = fields.Boolean(string="Portal: emisiones")
    ins_portal_procedure = fields.Boolean(string="Portal: trámites")
    ins_portal_claim = fields.Boolean(string="Portal: siniestros")
    ins_portal_collection = fields.Boolean(string="Portal: cobranza")
    ins_portal_crm = fields.Boolean(string="Portal: CRM y prospectos")
    ins_portal_renewal = fields.Boolean(string="Portal: renovaciones (GMM)")
    ins_portal_anniversary = fields.Boolean(string="Portal: aniversarios (vida)")
    ins_portal_all = fields.Boolean(
        string="Ve los asuntos de todo el equipo",
        help="Supervisión: además de lo asignado a esta persona, ve y puede trabajar lo de los demás.",
    )
    ins_portal_access = fields.Boolean(
        string="Portal del equipo de seguros",
        compute="_compute_ins_portal_access",
    )

    @api.depends(*["ins_portal_%s" % b for b in PORTAL_BLOCKS], "ins_agent_ids")
    def _compute_ins_portal_access(self):
        for user in self:
            user.ins_portal_access = bool(user.ins_agent_ids) or any(user["ins_portal_%s" % b] for b in PORTAL_BLOCKS)

    @api.model_create_multi
    def create(self, vals_list):
        users = super().create(vals_list)
        users._ins_portal_grant_all()
        return users

    def write(self, vals):
        res = super().write(vals)
        if any(k.startswith("ins_portal_") for k in vals) and not self.env.context.get("ins_grant_all"):
            self._ins_portal_grant_all()
        return res

    def _ins_portal_grant_all(self):
        """Quien entra al equipo recibe todas las áreas y ve lo de todos (se deja marcado en su usuario)."""
        flags = {"ins_portal_%s" % b: True for b in PORTAL_BLOCKS}
        flags["ins_portal_all"] = True
        for user in self.sudo():
            if user.ins_portal_access and any(not user[k] for k in flags):
                user.with_context(ins_grant_all=True).write(flags)

    def _ins_portal_can(self, block):
        """Regla de la agencia: cada miembro del equipo ve todo, de todos y de cualquier área."""
        self.ensure_one()
        return bool(self.sudo().ins_portal_access)

    def action_insurance_make_portal(self):
        """Convierte un usuario interno en usuario de portal (Odoo 19 ya no muestra el tipo de usuario).

        Conserva sus bloques del portal del equipo y deja de ocupar licencia.
        """
        if not self.env.user.has_group("insurance_management.group_insurance_manager"):
            raise UserError(_("Solo un administrador de Seguros puede cambiar el tipo de usuario."))
        portal = self.env.ref("base.group_portal")
        for user in self:
            if user == self.env.user:
                raise UserError(_("No puedes convertir tu propio usuario en usuario de portal."))
            if user.has_group("base.group_system"):
                raise UserError(_("%s es administrador del sistema: quítale ese permiso antes de pasarlo a portal.") % user.name)
            if user.share:
                continue
            user.sudo().write({"group_ids": [(6, 0, [portal.id])]})
            user.partner_id.sudo().message_post(
                body=_("%s pasó a usuario de portal (portal del equipo de seguros).") % user.name,
                subtype_xmlid="mail.mt_note",
            )
        return True


class InsuranceProcedureType(models.Model):
    _name = "insurance.procedure.type"
    _description = "Tipo de trámite"
    _order = "sequence, name"

    name = fields.Char(string="Trámite", required=True, translate=True)
    code = fields.Char(string="Código")
    sequence = fields.Integer(default=10)
    days = fields.Integer(string="Plazo (días)", default=5, help="Días para resolverlo; propone la fecha límite.")
    icon = fields.Char(string="Icono", default="fa-file-text-o", help="Icono de Font Awesome para el portal.")
    requirements = fields.Text(string="Requisitos", help="Qué hay que pedir al cliente; se muestra en el portal.")
    is_other = fields.Boolean(string="Es «Otro»", help="Pide escribir a mano qué trámite es.")
    is_rehab = fields.Boolean(string="Es rehabilitación",
                              help="Sus fichas van al tablero de Rehabilitaciones (en Trámites y en Cobranza).")
    active = fields.Boolean(default=True)


class InsuranceProcedureTag(models.Model):
    _name = "insurance.procedure.tag"
    _description = "Etiqueta de trámite"
    _order = "name"

    name = fields.Char(string="Etiqueta", required=True)
    color = fields.Integer(string="Color", default=4)
    active = fields.Boolean(default=True)

    _name_uniq = models.Constraint("UNIQUE(name)", "Ya existe una etiqueta con ese nombre.")


class InsuranceProcedure(models.Model):
    _name = "insurance.procedure"
    _description = "Trámite de póliza"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_deadline, id desc"

    name = fields.Char(string="Folio", default=lambda self: _("Nuevo"), copy=False, readonly=True, index=True)
    type_id = fields.Many2one("insurance.procedure.type", string="Trámite", required=True, tracking=True)
    other_name = fields.Char(string="¿Qué trámite es?", tracking=True,
                             help="Cuando el tipo es «Otro», qué trámite es, escrito a mano.")
    is_other = fields.Boolean(related="type_id.is_other")
    policy_id = fields.Many2one("insurance.policy", string="Póliza", tracking=True, index=True)
    partner_id = fields.Many2one(
        "res.partner", string="Contratante", compute="_compute_partner_id", store=True, readonly=False,
        tracking=True, index=True,
    )
    insured_name = fields.Char(string="Asegurado", tracking=True)
    manual_policy_number = fields.Char(
        string="Número de póliza (escrito a mano)", tracking=True,
        help="Para pólizas que no están en Vive Seguro (por ejemplo de otra aseguradora): se conserva su número.")
    policy_number = fields.Char(string="Número de póliza", compute="_compute_policy_number", store=True, index=True)
    is_rehab = fields.Boolean(related="type_id.is_rehab", store=True, index=True, string="Rehabilitación")
    tag_ids = fields.Many2many("insurance.procedure.tag", string="Etiquetas")
    display_type_name = fields.Char(string="Trámite (nombre)", compute="_compute_display_type_name")
    user_id = fields.Many2one(
        "res.users", string="Asignado a", default=lambda self: self.env.user, tracking=True, index=True,
    )
    state = fields.Selection(
        PROCEDURE_STATES, string="Estado", default="new", required=True, tracking=True, index=True,
        group_expand="_expand_states",
    )
    date_start = fields.Date(string="Fecha de inicio", default=fields.Date.context_today, tracking=True)
    date_deadline = fields.Date(string="Fecha límite", tracking=True, index=True)
    date_done = fields.Date(string="Terminado el", copy=False)
    insurer_folio = fields.Char(string="Folio de la aseguradora", tracking=True)
    description = fields.Text(string="Qué solicita el cliente")
    result = fields.Text(string="Resultado")
    requirements = fields.Text(related="type_id.requirements")
    is_late = fields.Boolean(string="Atrasado", compute="_compute_is_late", search="_search_is_late")
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)

    @api.depends("policy_id")
    def _compute_partner_id(self):
        for proc in self:
            if proc.policy_id:
                proc.partner_id = proc.policy_id.partner_id

    @api.depends("policy_id.name", "manual_policy_number")
    def _compute_policy_number(self):
        for proc in self:
            proc.policy_number = proc.policy_id.name or (proc.manual_policy_number or "").strip() or False

    @api.depends("type_id", "other_name")
    def _compute_display_type_name(self):
        for proc in self:
            if proc.type_id.is_other and proc.other_name:
                proc.display_type_name = proc.other_name
            else:
                proc.display_type_name = proc.type_id.name or ""

    @api.onchange("policy_id")
    def _onchange_policy_insured(self):
        if self.policy_id and not self.insured_name:
            self.insured_name = self.policy_id._insurance_principal_insured()

    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for proc in self:
            proc.is_late = bool(
                proc.state not in ("done", "cancelled") and proc.date_deadline and proc.date_deadline < today
            )

    def _search_is_late(self, operator, value):
        domain = [("state", "not in", ["done", "cancelled"]), ("date_deadline", "<", fields.Date.context_today(self))]
        positive = (operator == "=") == bool(value)
        return domain if positive else ["!", "&"] + domain

    def _expand_states(self, states, domain):
        return [key for key, _label in PROCEDURE_STATES if key != "cancelled"]

    @api.model_create_multi
    def create(self, vals_list):
        Type = self.env["insurance.procedure.type"]
        for vals in vals_list:
            if not vals.get("name") or vals["name"] == _("Nuevo"):
                vals["name"] = self.env["ir.sequence"].next_by_code("insurance.procedure") or _("Nuevo")
            if not vals.get("date_deadline") and vals.get("type_id"):
                days = Type.browse(vals["type_id"]).days or 5
                start = fields.Date.to_date(vals.get("date_start")) or fields.Date.context_today(self)
                vals["date_deadline"] = start + relativedelta(days=days)
            if not vals.get("insured_name") and vals.get("policy_id"):
                vals["insured_name"] = self.env["insurance.policy"].browse(vals["policy_id"])._insurance_principal_insured() or False
        records = super().create(vals_list)
        for proc in records.filtered("user_id"):
            proc.message_subscribe(partner_ids=proc.user_id.partner_id.ids)
        return records

    def write(self, vals):
        if vals.get("state") == "done":
            vals.setdefault("date_done", fields.Date.context_today(self))
        elif vals.get("state") in ("new", "in_progress", "insurer"):
            vals.setdefault("date_done", False)
        res = super().write(vals)
        if vals.get("user_id"):
            for proc in self:
                proc.message_subscribe(partner_ids=proc.user_id.partner_id.ids)
        return res

    def action_start(self):
        self.write({"state": "in_progress"})

    def action_to_insurer(self):
        self.write({"state": "insurer"})

    def action_done(self):
        self.write({"state": "done"})

    def action_cancel(self):
        self.write({"state": "cancelled"})

    def action_reopen(self):
        self.write({"state": "in_progress"})


class InsurancePolicy(models.Model):
    _name = "insurance.policy"
    _inherit = ["insurance.policy", "insurance.team.assign.mixin"]

    emission_stage = fields.Selection(
        EMISSION_STAGES,
        string="Etapa de emisión",
        default="request",
        tracking=True,
        index=True,
        group_expand="_expand_emission_stage",
        help="Seguimiento de la emisión hasta entregar la póliza al cliente.",
    )
    delivery_date = fields.Date(string="Fecha de entrega", tracking=True, copy=False)
    delivery_method = fields.Selection(DELIVERY_METHODS, string="Entregada por", copy=False)
    procedure_ids = fields.One2many("insurance.procedure", "policy_id", string="Portal: trámites")
    procedure_count = fields.Integer(compute="_compute_procedure_count")

    def _expand_emission_stage(self, stages, domain):
        return [key for key, _label in EMISSION_STAGES]

    def _compute_procedure_count(self):
        data = self.env["insurance.procedure"]._read_group(
            [("policy_id", "in", self.ids)], ["policy_id"], ["__count"]
        )
        counts = {policy.id: count for policy, count in data}
        for policy in self:
            policy.procedure_count = counts.get(policy.id, 0)

    def write(self, vals):
        if vals.get("state") == "confirmed" and "emission_stage" not in vals:
            early = self.filtered(lambda p: p.emission_stage in ("request", "documents", "submitted"))
            if early:
                super(InsurancePolicy, early).write({"emission_stage": "issued"})
        if vals.get("emission_stage") == "delivered":
            vals.setdefault("delivery_date", fields.Date.context_today(self))
        return super().write(vals)

    def action_emission_next(self):
        keys = [key for key, _label in EMISSION_STAGES]
        for policy in self:
            index = keys.index(policy.emission_stage or "request")
            if index < len(keys) - 1:
                policy.emission_stage = keys[index + 1]

    def action_open_procedures(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Trámites"),
            "res_model": "insurance.procedure",
            "view_mode": "list,kanban,form",
            "domain": [("policy_id", "=", self.id)],
            "context": {"default_policy_id": self.id},
        }


class InsuranceClaim(models.Model):
    _name = "insurance.claim"
    _inherit = ["insurance.claim", "insurance.team.assign.mixin"]

    policy_number = fields.Char(related="policy_id.name", string="Número de póliza")


class CrmLead(models.Model):
    _name = "crm.lead"
    _inherit = ["crm.lead", "insurance.team.assign.mixin"]

    insurance_lost_note = fields.Char(string="Motivo (perdido / publicidad)")

    def _insurance_won_to_emission(self):
        """Al caer en una etapa ganada, el prospecto de seguros pasa solo a Emisiones › Solicitud."""
        for lead in self:
            if (lead.is_insurance_opportunity and lead.type == "opportunity" and lead.stage_id.is_won
                    and not lead.insurance_policy_id and lead.active):
                lead.action_insurance_to_emission()

    @api.model_create_multi
    def create(self, vals_list):
        leads = super().create(vals_list)
        leads.filtered(lambda l: l.stage_id.is_won)._insurance_won_to_emission()
        return leads

    def write(self, vals):
        res = super().write(vals)
        if vals.get("stage_id"):
            self._insurance_won_to_emission()
        return res

    def action_insurance_to_emission(self):
        """Prospecto ganado → solicitud de emisión (póliza en borrador) para el equipo."""
        self.ensure_one()
        if self.insurance_policy_id:
            return self.insurance_policy_id
        partner = self.partner_id
        if not partner:
            if not (self.contact_name or self.partner_name or self.name):
                raise UserError(_("Indique el nombre del cliente."))
            partner = self.env["res.partner"].create({
                "name": self.contact_name or self.partner_name or self.name,
                "email": self.email_from or False,
                "phone": self.phone or False,
            })
            self.partner_id = partner
        vals = {
            "partner_id": partner.id,
            "lead_id": self.id,
            "policy_type_id": self.insurance_policy_type_id.id or False,
            "offer_id": self.insurance_offer_id.id or False,
            "insurance_company_id": self.insurance_company_id.id or False,
            "policy_amount": self.expected_revenue or 0.0,
            "team_user_id": (self.team_user_id or self.env.user).id,
            "emission_stage": "request",
            "agent_id": self.env["insurance.agent"].sudo().search(
                [("user_id", "in", (self.team_user_id | self.user_id | self.env.user).ids)], limit=1).id or False,
        }
        policy = self.env["insurance.policy"].create({k: v for k, v in vals.items() if v is not False or k == "policy_amount"})
        self.insurance_policy_id = policy
        self.message_post(body=_("Se envió a emisión: %s") % policy.display_name)
        return policy


class InsuranceAgentPortal(models.Model):
    _inherit = "insurance.agent"

    portal_ready = fields.Boolean(string="Con acceso al portal", compute="_compute_portal_ready")

    @api.depends("user_id", "user_id.ins_portal_portfolio")
    def _compute_portal_ready(self):
        for agent in self:
            agent.portal_ready = bool(agent.user_id and agent.user_id.ins_portal_portfolio)

    def action_insurance_portal_access(self):
        """Activa al asesor en el portal (celular o tablet): crea su usuario de portal si no tiene,
        le habilita «Mi cartera» y CRM y le manda la invitación para crear su contraseña."""
        if not self.env.user.has_group("insurance_management.group_insurance_manager"):
            raise UserError(_("Solo un administrador de Seguros puede dar acceso al portal."))
        Users = self.env["res.users"].sudo().with_context(no_reset_password=True, active_test=False)
        invited = self.env["res.users"]
        for agent in self:
            email = (agent.email or agent.partner_id.email or "").strip()
            user = agent.user_id.sudo()
            if not user:
                if not email:
                    raise UserError(_("Captura el correo de %s: será su usuario para entrar.") % agent.name)
                user = Users.search([("login", "=ilike", email)], limit=1)
                if user and not user.active:
                    user.active = True
                if not user:
                    partner = agent.partner_id
                    if not partner:
                        partner = self.env["res.partner"].sudo().create({
                            "name": agent.name, "email": email, "phone": agent.mobile or False,
                        })
                        agent.partner_id = partner
                    elif not partner.email:
                        partner.email = email
                    user = Users.create({
                        "name": agent.name,
                        "login": email,
                        "email": email,
                        "partner_id": partner.id,
                        "group_ids": [(6, 0, [self.env.ref("base.group_portal").id])],
                    })
                    invited |= user
                agent.user_id = user
            user.write({"ins_portal_portfolio": True, "ins_portal_crm": True})
        for user in invited:
            try:
                user.with_context(create_user=True).action_reset_password()
            except Exception:  # sin servidor de correo: la contraseña se pone a mano
                invited -= user
        message = _("Listo: %s ya puede entrar al portal (/equipo) desde su celular o tablet.") % ", ".join(self.mapped("name"))
        if invited:
            message += " " + _("Se envió la invitación por correo para crear su contraseña.")
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {"title": _("Acceso al portal"), "message": message, "type": "success", "sticky": False,
                       "next": {"type": "ir.actions.act_window_close"}},
        }


FOLLOWUP_STATES = [
    ("contacted", "Cliente contactado"),
    ("quoted", "Propuesta enviada"),
    ("accepted", "Acepta"),
    ("declined", "No acepta"),
]
LOG_CHANNELS = [
    ("call", "Llamada"),
    ("whatsapp", "WhatsApp"),
    ("email", "Correo"),
    ("visit", "Visita"),
    ("other", "Otro"),
]


class InsurancePolicyType(models.Model):
    _inherit = "insurance.policy.type"

    renewal_kind = fields.Selection(
        [("renewal", "Renovación anual"), ("anniversary", "Aniversario"), ("none", "Sin seguimiento")],
        string="Seguimiento anual",
        default="none",
        help="Renovación anual: la póliza vence y se renueva cada año (gastos médicos mayores). "
             "Aniversario: la póliza sigue vigente y cada año cumple aniversario (vida).",
    )


class InsurancePolicyFollowup(models.Model):
    _inherit = "insurance.policy"

    renewal_kind = fields.Selection(related="policy_type_id.renewal_kind", string="Seguimiento anual")
    renewal_followup = fields.Selection(FOLLOWUP_STATES, string="Avance de renovación", tracking=True, copy=False)
    anniversary_followup = fields.Selection(FOLLOWUP_STATES, string="Avance del aniversario", tracking=True, copy=False)
    anniversary_year_done = fields.Integer(string="Aniversario atendido (año)", copy=False, tracking=True)
    next_anniversary = fields.Date(string="Próximo aniversario", compute="_compute_next_anniversary")

    @api.depends("coverage_start_date", "issue_date")
    def _compute_next_anniversary(self):
        today = fields.Date.context_today(self)
        for policy in self:
            start = policy.coverage_start_date or policy.issue_date
            if not start:
                policy.next_anniversary = False
                continue
            years = max(1, today.year - start.year)
            candidate = start + relativedelta(years=years)
            # aniversario de este año aún reciente (15 días) cuenta como el "próximo"
            if candidate < today - relativedelta(days=15):
                candidate = start + relativedelta(years=years + 1)
            policy.next_anniversary = candidate

    def write(self, vals):
        if vals.get("anniversary_followup") in ("accepted", "declined"):
            for policy in self.filtered("next_anniversary"):
                policy.anniversary_year_done = policy.next_anniversary.year
        return super().write(vals)


class InsurancePolicyPrincipal(models.Model):
    _inherit = "insurance.policy"
    # en los campos de póliza (trámites, siniestros…) se busca por número, contratante o asegurado
    _rec_names_search = ["name", "partner_id.name", "insured_partner_id.name", "member_ids.name"]

    @api.depends("name", "partner_id.name")
    def _compute_display_name(self):
        for policy in self:
            policy.display_name = " · ".join(filter(None, [policy.name, policy.partner_id.name])) or policy.name or ""

    portal_status = fields.Selection(
        [("in_force", "En vigor"), ("extended", "Vigor prorrogado"), ("cancelled", "Anulado")],
        string="Estatus", compute="_compute_portal_status", store=True, readonly=False, index=True,
        help="Estatus de la póliza como lo muestra la aseguradora.")

    @api.depends("state")
    def _compute_portal_status(self):
        for policy in self:
            if policy.state == "cancelled":
                policy.portal_status = "cancelled"
            elif policy.portal_status == "extended" and policy.state != "draft":
                continue
            elif policy.state in ("confirmed", "expired", "done"):
                policy.portal_status = "in_force"
            elif not policy.portal_status:
                policy.portal_status = "in_force"

    def _insurance_principal_insured(self):
        """Nombre del asegurado titular de la póliza (o el primero de la lista)."""
        self.ensure_one()
        members = self.member_ids.filtered(lambda m: m.insured_role == "insured")
        holder = members.filtered("is_holder")[:1] or members[:1]
        return holder.name or self.partner_id.name or ""

