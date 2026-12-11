# -*- coding: utf-8 -*-
"""Portal del equipo (/equipo): emisiones, trámites, siniestros, cobranza y CRM.

Pantallas sencillas para las asistentes del agente, pensadas para el celular y la
computadora. La lógica y los permisos viven en el modelo ``insurance.team.portal``.
"""

import logging
import re
from urllib.parse import quote, urlencode

from odoo import _, http
from odoo.exceptions import AccessError, MissingError, UserError, ValidationError
from odoo.http import content_disposition, request

from odoo.addons.portal.controllers.portal import CustomerPortal

from ..models.insurance_team_portal import CLAIM_COLUMNS, REHAB_COLUMNS
from ..models.insurance_team import EMISSION_STAGES, FOLLOWUP_STATES, LOG_CHANNELS, PROCEDURE_STATES

_logger = logging.getLogger(__name__)

SLUGS = {
    "emisiones": "emission",
    "tramites": "procedure",
    "siniestros": "claim",
    "cobranza": "collection",
    "crm": "crm",
    "cartera": "portfolio",
    "renovaciones": "renewal",
    "aniversarios": "anniversary",
}
BLOCK_URL = {v: "/equipo/" + k for k, v in SLUGS.items()}
# Hospitalizaciones / programaciones: siniestros de pago directo o programación de cirugía
BLOCK_URL["hospital"] = "/equipo/siniestros?modo=pd"
BLOCK_URL["stats"] = "/equipo/estadisticas"
SEARCH_PAGES = ("portfolio", "crm", "emission", "collection", "anniversary", "renewal", "procedure", "claim", "hospital")
BLOCK_URL["messages"] = "/equipo/mensajes"
BLOCK_URL["firstyear"] = "/equipo/primer-ano"
# Mismo orden que el menú de la plataforma (Cobranza, Tablero, CRM, Pólizas, Renovaciones, Trámites, Siniestros…)
NAV = [
    ("collection", "Cobranza", "fa-money"),
    ("crm", "CRM", "fa-handshake-o"),
    ("portfolio", "Mi cartera", "fa-briefcase"),
    ("emission", "Emisiones", "fa-pencil-square-o"),
    ("renewal", "Renovación", "fa-refresh"),
    ("anniversary", "Aniversario", "fa-gift"),
    ("procedure", "Trámites", "fa-clipboard"),
    ("claim", "Siniestros", "fa-ambulance"),
    ("hospital", "Hospitalizaciones / Programaciones", "fa-hospital-o"),
    ("stats", "Estadísticas", "fa-bar-chart"),
    ("firstyear", "Primer año", "fa-rocket"),
    ("messages", "Mensajes", "fa-bullhorn"),
]
CLAIM_STATE_LABELS = {
    "draft": "Aviso", "documents": "Documentos", "review": "En evaluación", "authorized": "Autorizado",
    "paid": "Pagado", "rejected": "Rechazado", "closed": "Cerrado",
}
COLLECTION_STAGE_LABELS = {
    "grace": ("En gracia", "ok"), "auto_charge": ("Cobro automático", "ok"), "extension": ("Prórroga", "warn"),
    "protection": ("Amparo", "bad"), "lapsed": ("Sin pago", "bad"), "paid": ("Pagada", "ok"),
    "cancelled": ("Cancelada", "na"),
}
ERRORS = (UserError, ValidationError, AccessError, MissingError, ValueError)


def _msg(error):
    return str(error.args[0] if getattr(error, "args", None) else error)


class InsuranceTeamPortal(http.Controller):

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _svc():
        # en el idioma del usuario (como la plataforma): nombres de etapas, ramos, etc. iguales en ambos lados
        user = request.env.user
        return request.env["insurance.team.portal"].with_context(lang=user.lang or request.env.lang)

    @staticmethod
    def _back(url, error=None, ok=None, **params):
        if error:
            params["error"] = error
        if ok:
            params["ok"] = ok
        params = {k: v for k, v in params.items() if v}
        return request.redirect(url + (("&" if "?" in url else "?") + urlencode(params) if params else ""))

    def _render(self, template, page="home", **values):
        svc = self._svc()
        base = CustomerPortal()._prepare_portal_layout_values()
        blocks = dict(svc.blocks())
        blocks["hospital"] = blocks.get("claim")
        blocks["stats"] = True
        blocks["messages"] = request.env.user._ins_portal_can("messages")
        blocks["firstyear"] = request.env.user._ins_portal_can("messages")
        base.update({
            "page_name": "insurance_team",
            "team_page": page,
            "svc": svc,
            "blocks": blocks,
            "nav": [n for n in NAV if blocks.get(n[0])],
            "block_url": BLOCK_URL,
            "sees_all": svc.can_see_team(),
            "scope_label": svc.scope_label(),
            "scope": self._scope(svc),
            "insurer_contacts": svc.insurer_contacts(),
            "scope_q": "ver=mio" if svc.can_see_team() and self._scope(svc) == "mine" else "",
            "error": request.params.get("error"),
            "ok": request.params.get("ok"),
            "money": svc.money,
            "today": svc.today(),
            "claim_states": CLAIM_STATE_LABELS,
            "collection_stages": COLLECTION_STAGE_LABELS,
            "emission_stages": svc.column_options("emission"),
            "procedure_states": svc.column_options("procedure"),
            "claim_columns": svc.column_options("claim"),
            "rehab_states": svc.column_options("rehab"),
            "user": request.env.user,
            "today_label": self._today_label(svc.today()),
        })
        base.update(values)
        return request.render(template, base)

    @staticmethod
    def _today_label(day):
        days = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
        months = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
                  "octubre", "noviembre", "diciembre"]
        return ("%s %s de %s" % (days[day.weekday()], day.day, months[day.month - 1])).capitalize()

    def _guard(self, block):
        if not request.env.user._ins_portal_can(block):
            return request.redirect("/equipo")
        return None

    @staticmethod
    def _files(name="files"):
        return request.httprequest.files.getlist(name)

    @staticmethod
    def _post_with_tags():
        """Parámetros del formulario, conservando todas las etiquetas marcadas (casillas con el mismo nombre)."""
        post = dict(request.params)
        post["tag_ids"] = request.httprequest.form.getlist("tag_ids")
        post["next_guest_ids"] = request.httprequest.form.getlist("next_guest_ids")
        return post

    def _log_values(self):
        """Datos que usan los formularios de "registrar avance"."""
        svc = self._svc()
        Task = request.env["insurance.task"]
        return {
            "channels": LOG_CHANNELS,
            "task_types": Task._fields["task_type"]._description_selection(request.env),
            "members": svc.team_members(),
            "followup_states": FOLLOWUP_STATES,
            "all_tags": request.env["crm.tag"].sudo().search([]),
        }

    def _scope(self, svc=None):
        """Siempre se ve la información de todo el equipo (ya no hay filtro «Lo mío»)."""
        return "all"

    # ------------------------------------------------------------------ inicio
    @http.route(["/equipo"], type="http", auth="user", website=True)
    def team_home(self, **kw):
        if not request.env.user.ins_portal_access:
            return self._render("insurance_management.team_no_access", page="none")
        svc = self._svc()
        # La portada muestra lo del equipo (o de la empresa) por defecto; «Lo mío» con ?ver=mio
        return self._render("insurance_management.team_home", "home", dash=svc.home(self._scope(svc)),
                            **self._log_values())

    @http.route(["/equipo/<string:slug>/<int:record_id>/folio"], type="http", auth="user", website=True, methods=["POST"])
    def team_set_folio(self, slug, record_id, folio=None, **post):
        block = {"tramites": "procedure", "siniestros": "claim"}.get(slug)
        if not block:
            raise request.not_found()
        url = "/equipo/%s/%s" % (slug, record_id)
        try:
            self._svc().set_insurer_folio(block, record_id, folio)
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=_("Folio guardado."))

    # ------------------------------------------------------------------ búsqueda y ficha completa
    def _sel(self, model, field):
        return dict(request.env[model]._fields[field]._description_selection(request.env))

    @http.route(["/equipo/buscar"], type="http", auth="user", website=True)
    def team_search(self, q=None, en=None, **kw):
        if not request.env.user.ins_portal_access:
            return request.redirect("/equipo")
        svc = self._svc()
        block = en if en in SEARCH_PAGES else "home"
        res = svc.search_all(q, block)
        # una sola póliza y nada más: directo a su ficha
        if len(res["policies"]) == 1 and res["total"] == 1:
            return request.redirect("/equipo/poliza/%s?q=%s&en=%s" % (res["policies"].id, quote(res["q"]), block))
        return self._render("insurance_management.team_search", block, res=res, search_en=block,
                            portal_labels=self._sel("insurance.policy", "portal_status"),
                            emission_labels=dict(EMISSION_STAGES), procedure_labels=dict(PROCEDURE_STATES),
                            claim_labels=self._sel("insurance.claim", "state"))

    @http.route(["/equipo/poliza/<int:policy_id>"], type="http", auth="user", website=True)
    def team_policy360(self, policy_id, q=None, en=None, **kw):
        if not request.env.user.ins_portal_access:
            return request.redirect("/equipo")
        svc = self._svc()
        try:
            data = svc.policy_360(policy_id)
        except ERRORS:
            return self._back("/equipo", error=_("La póliza no existe o no está en tu cartera."))
        block = en if en in SEARCH_PAGES else "home"
        return self._render("insurance_management.team_policy360", block, d=data, search_q=q or "", search_en=block,
                            portal_labels=self._sel("insurance.policy", "portal_status"),
                            renewal_labels=self._sel("insurance.policy", "renewal_state"),
                            freq_labels=self._sel("insurance.policy", "premium_type"),
                            coll_labels=self._sel("insurance.policy", "coll_status"),
                            emission_labels=dict(EMISSION_STAGES), procedure_labels=dict(PROCEDURE_STATES),
                            claim_labels=self._sel("insurance.claim", "state"),
                            notice_labels=self._sel("insurance.collection.notice", "state"))

    # ------------------------------------------------------------------ etapas de los tableros
    @http.route(["/equipo/etapas/<string:board>"], type="http", auth="user", website=True, methods=["GET"])
    def team_stages(self, board, **kw):
        svc = self._svc()
        try:
            info = svc.stage_board_info(board)
        except ERRORS as e:
            return self._back("/equipo", error=_msg(e))
        page = {"crm": "crm", "emission": "emission", "claim": "claim"}.get(board, "procedure")
        return self._render("insurance_management.team_stages", page, info=info, rows=svc.stage_list(board))

    @http.route(["/equipo/etapas/<string:board>/<string:op>",
                 "/equipo/etapas/<string:board>/<string:op>/<int:stage_id>"],
                type="http", auth="user", website=True, methods=["POST"])
    def team_stages_op(self, board, op, stage_id=None, **post):
        svc = self._svc()
        url = "/equipo/etapas/%s" % board
        try:
            if op == "guardar":
                svc.stage_save(board, post)
                msg = _("Etapas guardadas.")
            elif op == "agregar":
                msg = _("Etapa «%s» creada.") % svc.stage_add(board, post).name
            elif op in ("subir", "bajar") and stage_id:
                svc.stage_reorder(board, stage_id, "up" if op == "subir" else "down")
                msg = _("Orden actualizado.")
            elif op == "eliminar" and stage_id:
                msg = _("Etapa «%s» eliminada; sus fichas pasaron a la etapa anterior.") % svc.stage_delete(board, stage_id)
            else:
                raise UserError(_("Operación no válida."))
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=msg)

    # ------------------------------------------------------------------ filtrar pólizas
    @http.route(["/equipo/polizas"], type="http", auth="user", website=True)
    def team_policy_filter(self, **f):
        if not request.env.user.ins_portal_access:
            return request.redirect("/equipo")
        svc = self._svc()
        f = {k: v for k, v in f.items() if isinstance(v, str)}
        if f.get("csv"):
            data = svc.policy_filter_csv(f)
            return request.make_response(data.encode("utf-8"), headers=[
                ("Content-Type", "text/csv; charset=utf-8"),
                ("Content-Disposition", 'attachment; filename="polizas_filtradas.csv"')])
        policies, total = svc.policy_filter(f)
        active = {k: v for k, v in f.items() if v and k not in ("orden",)}
        from urllib.parse import urlencode
        return self._render("insurance_management.team_policy_filter", "portfolio", policies=policies, total=total,
                            f=f, opt=svc.policy_filter_options(), active_filters=active,
                            csv_url="/equipo/polizas?" + urlencode(dict(f, csv=1)),
                            portal_labels=self._sel("insurance.policy", "portal_status"),
                            freq_labels=self._sel("insurance.policy", "premium_type"))

    # ------------------------------------------------------------------ modificar / eliminar póliza
    @http.route(["/equipo/poliza/<int:policy_id>/editar"], type="http", auth="user", website=True,
                methods=["GET", "POST"])
    def team_policy_edit(self, policy_id, **post):
        if not request.env.user.ins_portal_access:
            return request.redirect("/equipo")
        svc = self._svc()
        url = "/equipo/poliza/%s" % policy_id
        if request.httprequest.method == "POST":
            try:
                svc.policy_update(policy_id, post)
            except ERRORS as e:
                return self._back(url + "/editar", error=_msg(e))
            return self._back(url, ok=_("Cambios guardados."))
        try:
            policy = svc._policy_editable(policy_id)
        except ERRORS:
            return self._back("/equipo", error=_("La póliza no existe o no está en tu cartera."))
        Policy = request.env["insurance.policy"]
        sel = {f: Policy._fields[f]._description_selection(request.env)
               for f, _l, kind in svc.policy_edit_fields() if kind == "selection"}
        return self._render("insurance_management.team_policy_edit", "home", policy=policy, cat=svc.catalogs(),
                            edit_fields=svc.policy_edit_fields(), sel=sel)

    @http.route(["/equipo/poliza/<int:policy_id>/eliminar"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_policy_remove(self, policy_id, modo=None, **kw):
        if not request.env.user.ins_portal_access:
            return request.redirect("/equipo")
        try:
            msg = self._svc().policy_remove(policy_id, modo)
        except ERRORS as e:
            return self._back("/equipo/poliza/%s" % policy_id, error=_msg(e))
        if modo == "delete":
            return self._back("/equipo/cartera" if request.env.user._ins_portal_can("portfolio") else "/equipo", ok=msg)
        return self._back("/equipo/poliza/%s" % policy_id, ok=msg)

    # ------------------------------------------------------------------ pólizas de primer año
    @http.route(["/equipo/primer-ano"], type="http", auth="user", website=True)
    def team_firstyear(self, sec="gmm", mes=None, modo="acum", prod=None, luz=None, kpi=None, **kw):
        if redirect := self._guard("messages"):
            return redirect
        svc = self._svc()
        data = svc.firstyear(self._scope(svc), sec, mes, "mes" if modo == "mes" else "acum", prod or None,
                             luz or None, kpi or None)
        params = {"sec": data["section"], "mes": data["start"].strftime("%Y-%m"), "modo": data["mode"]}
        if prod:
            params["prod"] = prod
        if request.params.get("ver") == "mio":
            params["ver"] = "mio"
        return self._render("insurance_management.team_firstyear", "firstyear", fy=data,
                            fy_q=lambda **upd: "/equipo/primer-ano?" + urlencode(
                                {k: v for k, v in dict(params, **upd).items() if v}),
                            can_pay=request.env.user._ins_portal_can("collection"),
                            can_portfolio=request.env.user._ins_portal_can("portfolio"))

    # ------------------------------------------------------------------ mensajes masivos
    MESSAGE_FILTERS = ("ramo", "producto", "estatus", "q", "correo")

    @http.route(["/equipo/mensajes"], type="http", auth="user", website=True, methods=["GET"])
    def team_messages(self, canal="correo", **kw):
        if redirect := self._guard("messages"):
            return redirect
        svc = self._svc()
        filters = {k: kw.get(k) for k in self.MESSAGE_FILTERS if kw.get(k)}
        for key in ("ramo", "producto"):
            if filters.get(key) and not str(filters[key]).isdigit():
                filters.pop(key)
        rows = svc.message_audience(self._scope(svc), filters)
        return self._render("insurance_management.team_messages", "messages", rows=rows, filters=filters,
                            mcat=svc.message_catalogs(), history=svc.message_history(), canal=canal,
                            mail_ready=svc.message_mail_ready(),
                            filter_q=urlencode({k: v for k, v in filters.items()}))

    @http.route(["/equipo/mensajes/preparar"], type="http", auth="user", website=True, methods=["POST"])
    def team_message_prepare(self, **post):
        if redirect := self._guard("messages"):
            return redirect
        post = dict(post)
        post["partner_ids"] = request.httprequest.form.getlist("partner_ids")
        svc = self._svc()
        try:
            msg = svc.message_create(self._scope(svc), post, self._files())
        except ERRORS as e:
            back = {k: post.get(k) for k in self.MESSAGE_FILTERS if post.get(k)}
            return self._back("/equipo/mensajes", error=_msg(e), **back)
        return request.redirect("/equipo/mensajes/%s" % msg.id)

    @http.route(["/equipo/mensajes/correos"], type="http", auth="user", website=True, methods=["POST"])
    def team_message_emails(self, **post):
        if redirect := self._guard("messages"):
            return redirect
        post = dict(post)
        back = {k: post.get(k) for k in self.MESSAGE_FILTERS if post.get(k)}
        svc = self._svc()
        try:
            n = svc.message_save_emails(self._scope(svc), post)
        except ERRORS as e:
            return self._back("/equipo/mensajes", error=_msg(e), **back)
        ok = ("%s correo(s) guardado(s) en el contacto." % n) if n else "No había correos nuevos que guardar."
        return self._back("/equipo/mensajes", ok=ok, **back)

    @http.route(["/equipo/mensajes/<int:msg_id>"], type="http", auth="user", website=True, methods=["GET"])
    def team_message(self, msg_id, **kw):
        if redirect := self._guard("messages"):
            return redirect
        svc = self._svc()
        try:
            msg = svc.message_get(msg_id)
        except ERRORS:
            return request.redirect("/equipo/mensajes")
        first = msg.partner_ids[:1]
        return self._render("insurance_management.team_message", "messages", msg=msg,
                            preview=msg._render_for(first) if first else msg.body_html,
                            mail_ready=svc.message_mail_ready())

    @http.route(["/equipo/mensajes/<int:msg_id>/<string:op>"], type="http", auth="user", website=True, methods=["POST"])
    def team_message_op(self, msg_id, op, **post):
        svc = self._svc()
        try:
            if op == "enviar":
                msg = svc.message_send(msg_id)
                return self._back("/equipo/mensajes/%s" % msg_id,
                                  ok=_("Listo: %s correos en camino, uno por cliente.") % len(msg.partner_ids))
            if op == "descartar":
                svc.message_discard(msg_id)
                return self._back("/equipo/mensajes", ok=_("Borrador descartado."))
        except ERRORS as e:
            return self._back("/equipo/mensajes/%s" % msg_id, error=_msg(e))
        raise request.not_found()

    # ------------------------------------------------------------------ estadísticas
    @http.route(["/equipo/estadisticas"], type="http", auth="user", website=True)
    def team_stats(self, mes=None, **kw):
        if not request.env.user.ins_portal_access:
            return request.redirect("/equipo")
        svc = self._svc()
        return self._render("insurance_management.team_stats", "stats", st=svc.stats(self._scope(svc), mes))

    # ------------------------------------------------------------------ actividades
    @http.route(["/equipo/actividad/<int:task_id>"], type="http", auth="user", website=True)
    def team_activity(self, task_id, **kw):
        svc = self._svc()
        try:
            task = svc.activity(task_id)
        except ERRORS:
            return request.redirect("/equipo")
        back = kw.get("back") if (kw.get("back") or "").startswith("/equipo") else "/equipo"
        return self._render("insurance_management.team_activity", "home", task=task, link=svc.activity_links(task),
                            phone=svc.task_phone(task), back=back, **self._log_values())

    @http.route(["/equipo/actividad/<int:task_id>/registro"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_activity_log(self, task_id, **kw):
        svc = self._svc()
        post = self._post_with_tags()
        back = post.get("back") if (post.get("back") or "").startswith("/equipo") else "/equipo"
        try:
            task = svc.activity(task_id)
            nxt = svc.log_progress(post, task=task)
        except ERRORS as e:
            return self._back(back, error=_msg(e))
        ok = _("Avance guardado.")
        if post.get("done"):
            ok = _("Actividad hecha.")
        if nxt:
            ok += " " + _("Siguiente actividad agendada para %s.") % (nxt.user_id.name if nxt.user_id != request.env.user else _("ti"))
            if nxt.attendee_user_ids:
                ok += " " + _("Invitados: %s.") % ", ".join(nxt.attendee_user_ids.mapped("name"))
        return self._back(back, ok=ok)

    @http.route(["/equipo/tarea/<int:task_id>/hecha"], type="http", auth="user", website=True, methods=["POST"])
    def team_task_done(self, task_id, **kw):
        try:
            self._svc().task_done(task_id)
        except ERRORS as e:
            return self._back("/equipo", error=_msg(e))
        return self._back("/equipo", ok=_("Tarea marcada como hecha."))

    @http.route(["/equipo/api/polizas"], type="jsonrpc", auth="user")
    def team_api_policies(self, block, q="", **kw):
        try:
            return {"ok": True, "items": self._svc().policy_search(block, q)}
        except ERRORS as e:
            return {"ok": False, "error": _msg(e), "items": []}

    @http.route(["/equipo/api/contactos"], type="jsonrpc", auth="user")
    def team_api_partners(self, block, q="", **kw):
        try:
            return {"ok": True, "items": self._svc().partner_search(block, q)}
        except ERRORS as e:
            return {"ok": False, "error": _msg(e), "items": []}

    @http.route(["/equipo/api/mover"], type="jsonrpc", auth="user")
    def team_api_move(self, block, record_id, column, order=None, position=None, **kw):
        try:
            self._svc().move(block, int(record_id), column, order=order, position=position)
            return {"ok": True}
        except ERRORS as e:
            return {"ok": False, "error": _msg(e)}

    @http.route(["/equipo/nota/<string:slug>/<int:record_id>"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_note(self, slug, record_id, body=None, back=None, **kw):
        block = SLUGS.get(slug)
        url = back if back and back.startswith("/equipo") else "/equipo"
        try:
            self._svc().post_note(block, record_id, body, self._files())
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=_("Nota guardada."))

    @http.route(["/equipo/ver"], type="http", auth="user", website=True)
    def team_viewer(self, u=None, volver=None, **kw):
        """Visor de documentos con barra de «Regresar» siempre visible (pensado para el celular).

        Solo abre archivos del propio portal: adjuntos (/equipo/archivo/…) y PDFs (/equipo/pdf/…).
        """
        url = (u or "").strip()
        if not re.match(r"^/equipo/(archivo/[a-z]+/\d+/\d+|pdf/[a-z]+/\d+)$", url):
            raise request.not_found()
        name, kind = _("Documento"), "pdf"
        match = re.match(r"^/equipo/archivo/([a-z]+)/(\d+)/(\d+)$", url)
        if match:
            attachment = self._team_attachment(match.group(1), int(match.group(2)), int(match.group(3)))
            name = attachment.name or name
            mime = attachment.mimetype or ""
            kind = "pdf" if mime == "application/pdf" else ("image" if mime.startswith("image/") else "file")
        else:
            name = {"emisiones": _("Resumen de póliza"), "cartera": _("Resumen de póliza"),
                    "siniestros": _("Seguimiento del siniestro"), "cobranza": _("Comprobante de pago")}.get(
                url.split("/")[3], name)
        back = volver if volver and volver.startswith("/equipo") and "//" not in volver else "/equipo"
        html = request.env["ir.qweb"]._render("insurance_management.team_viewer", {
            "file_url": url, "name": name, "kind": kind, "back": back,
            "pdfjs": "/web/static/lib/pdfjs/web/viewer.html?file=%s" % quote(url, safe=""),
        })
        return request.make_response("<!DOCTYPE html>\n" + html, headers=[("Content-Type", "text/html; charset=utf-8")])

    def _team_attachment(self, slug, record_id, attachment_id):
        block = SLUGS.get(slug)
        try:
            record = self._svc()._record(block, record_id)
        except ERRORS:
            raise request.not_found()
        attachment = request.env["ir.attachment"].sudo().browse(attachment_id).exists()
        allowed = attachment and (
            (attachment.res_model == record._name and attachment.res_id == record.id)
            or (block == "claim" and attachment.res_model == "insurance.document"
                and attachment.res_id in record.document_ids.ids)
            or attachment.id in record.message_ids.attachment_ids.ids
            or (record._name in ("crm.lead", "insurance.policy") and attachment.id in (
                record.req_address_proof_ids | record.req_prev_policy_ids | record.req_payment_proof_ids).ids)
        )
        if not allowed:
            raise request.not_found()
        return attachment

    @http.route(["/equipo/archivo/<string:slug>/<int:record_id>/<int:attachment_id>"], type="http", auth="user")
    def team_file(self, slug, record_id, attachment_id, **kw):
        attachment = self._team_attachment(slug, record_id, attachment_id)
        return request.env["ir.binary"]._get_stream_from(attachment).get_response(as_attachment=bool(kw.get("descargar")))

    @http.route(["/equipo/pdf/<string:slug>/<int:record_id>"], type="http", auth="user")
    def team_pdf(self, slug, record_id, **kw):
        """PDF con la marca de la agencia: resumen de póliza, seguimiento de siniestro o comprobante de pago."""
        reports = {
            "emisiones": "insurance_management.action_report_insurance_policy",
            "cartera": "insurance_management.action_report_insurance_policy",
            "siniestros": "insurance_management.action_report_insurance_claim",
            "cobranza": "insurance_management.action_report_insurance_receipt",
        }
        block = SLUGS.get(slug)
        if slug not in reports:
            raise request.not_found()
        try:
            record = self._svc()._record(block, record_id)
        except ERRORS:
            raise request.not_found()
        if slug == "cobranza" and record.state != "paid":
            raise request.not_found()
        Report = request.env["ir.actions.report"].sudo()
        pdf, _type = Report._render_qweb_pdf(reports[slug], record.ids)
        name = {"emisiones": "Poliza", "cartera": "Poliza", "siniestros": "Siniestro", "cobranza": "Comprobante"}[slug]
        filename = "%s-%s.pdf" % (name, (record.display_name or str(record.id)).replace("/", "-"))
        return request.make_response(pdf, headers=[
            ("Content-Type", "application/pdf"),
            ("Content-Length", len(pdf)),
            ("Content-Disposition", content_disposition(filename, disposition_type="inline")),
        ])

    # ------------------------------------------------------------------ mi cartera (asesor)
    @http.route(["/equipo/cartera"], type="http", auth="user", website=True)
    def team_portfolio(self, vista="attention", q=None, **kw):
        if redirect := self._guard("portfolio"):
            return redirect
        svc = self._svc()
        data = svc.portfolio(self._scope(), vista, q)
        renewal_labels = dict(request.env["insurance.policy"]._fields["renewal_state"]._description_selection(request.env))
        commission_labels = dict(request.env["insurance.commission"]._fields["state"]._description_selection(request.env))
        return self._render("insurance_management.team_portfolio", "portfolio", data=data, view=vista, q=q or "",
                            renewal_labels=renewal_labels, commission_labels=commission_labels)

    @http.route(["/equipo/cartera/<int:policy_id>"], type="http", auth="user", website=True)
    def team_portfolio_policy(self, policy_id, **kw):
        if redirect := self._guard("portfolio"):
            return redirect
        svc = self._svc()
        try:
            policy = svc.portfolio_policy(policy_id)
        except ERRORS:
            return request.redirect("/equipo/cartera")
        renewal_labels = dict(request.env["insurance.policy"]._fields["renewal_state"]._description_selection(request.env))
        return self._render("insurance_management.team_portfolio_policy", "portfolio", policy=policy,
                            timeline=svc.timeline(policy), renewal_labels=renewal_labels)

    # ------------------------------------------------------------------ emisiones
    @http.route(["/equipo/emisiones"], type="http", auth="user", website=True)
    def team_emissions(self, **kw):
        if redirect := self._guard("emission"):
            return redirect
        return self._render("insurance_management.team_emissions", "emission",
                            columns=self._svc().emission_board(self._scope()))

    @http.route(["/equipo/emisiones/nueva"], type="http", auth="user", website=True, methods=["GET"])
    def team_emission_new(self, **kw):
        if redirect := self._guard("emission"):
            return redirect
        return self._render("insurance_management.team_emission_new", "emission", cat=self._svc().catalogs())

    @http.route(["/equipo/emisiones/nueva"], type="http", auth="user", website=True, methods=["POST"])
    def team_emission_create(self, **post):
        if redirect := self._guard("emission"):
            return redirect
        try:
            policy = self._svc().emission_create(post)
        except ERRORS as e:
            return self._back("/equipo/emisiones/nueva", error=_msg(e))
        return self._back("/equipo/emisiones/%s" % policy.id, ok=_("Solicitud creada."))

    @http.route(["/equipo/emisiones/caratula"], type="http", auth="user", website=True, methods=["POST"])
    def team_emission_caratula(self, **post):
        if redirect := self._guard("emission"):
            return redirect
        try:
            policy, warning = self._svc().emission_from_caratula(request.httprequest.files.get("caratula"))
        except ERRORS as e:
            return self._back("/equipo/emisiones", error=_msg(e))
        except Exception as e:  # PDF dañado u otro error de lectura
            _logger.exception("Error al cargar carátula desde el portal")
            return self._back("/equipo/emisiones", error=_("No se pudo leer el PDF: %s") % e)
        ok = _("Póliza %s cargada desde la carátula.") % policy.name
        if warning:
            ok += " " + _("Revisa: %s") % warning.replace("\n", " ")
        return self._back("/equipo/emisiones/%s" % policy.id, ok=ok)

    @http.route(["/equipo/emisiones/<int:policy_id>"], type="http", auth="user", website=True)
    def team_emission(self, policy_id, **kw):
        if redirect := self._guard("emission"):
            return redirect
        try:
            policy = self._svc()._record("emission", policy_id)
        except ERRORS:
            return request.redirect("/equipo/emisiones")
        return self._render("insurance_management.team_emission", "emission", policy=policy,
                            cat=self._svc().catalogs(), timeline=self._svc().timeline(policy))

    @http.route(["/equipo/emisiones/<int:policy_id>/etapa"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_emission_move(self, policy_id, stage=None, **post):
        url = "/equipo/emisiones/%s" % policy_id
        try:
            self._svc().emission_move(policy_id, stage or "next", post)
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=_("Etapa actualizada."))

    # ------------------------------------------------------------------ trámites
    @http.route(["/equipo/tramites"], type="http", auth="user", website=True)
    def team_procedures(self, tipo=None, etiqueta=None, **kw):
        if redirect := self._guard("procedure"):
            return redirect
        svc = self._svc()
        type_id = int(tipo) if tipo and tipo.isdigit() else 0
        tag_id = int(etiqueta) if etiqueta and etiqueta.isdigit() else 0
        return self._render("insurance_management.team_procedures", "procedure",
                            columns=svc.procedure_board(self._scope(), type_id or None, tag_id or None),
                            rehab_columns=svc.rehab_board(self._scope(), tag_id or None),
                            cat=svc.catalogs(), current_type=type_id, current_tag=tag_id)

    @staticmethod
    def _proc_page(proc=None, rehab=False):
        """Pestaña marcada: quien solo tiene Cobranza ve las rehabilitaciones dentro de Cobranza."""
        if (rehab or (proc and proc.is_rehab)) and not request.env.user._ins_portal_can("procedure"):
            return "collection"
        return "procedure"

    def _procedure_form(self, proc=None, values=None, rehab=False):
        svc = self._svc()
        tipo = request.params.get("tipo")
        rehab = rehab or bool(proc and proc.is_rehab)
        current_type = proc.type_id.id if proc else (int(tipo) if tipo and tipo.isdigit() else 0)
        if rehab and not proc:
            current_type = svc.rehab_type().id
        prefill, origin = None, request.params.get("origen")
        origin = origin if origin in ("renovaciones", "aniversarios") else None
        poliza = request.params.get("poliza")
        if not proc and poliza and str(poliza).isdigit():
            try:
                prefill = svc.followup_policy("renewal" if origin != "aniversarios" else "anniversary", int(poliza))
            except ERRORS:
                prefill = None
        return self._render("insurance_management.team_procedure_new", self._proc_page(proc, rehab),
                            cat=svc.catalogs(), policies=[], proc=proc, form=values or {},
                            current_type=current_type, rehab=rehab, prefill=prefill, origin=origin)

    @http.route(["/equipo/tramites/nuevo"], type="http", auth="user", website=True, methods=["GET"])
    def team_procedure_new(self, rehab=None, **kw):
        if redirect := self._guard("rehab" if rehab else "procedure"):
            return redirect
        return self._procedure_form(rehab=bool(rehab))

    @http.route(["/equipo/tramites/nuevo"], type="http", auth="user", website=True, methods=["POST"])
    def team_procedure_create(self, **post):
        if redirect := self._guard("rehab"):
            return redirect
        try:
            proc = self._svc().procedure_create(self._post_with_tags(), self._files())
        except ERRORS as e:
            return self._back("/equipo/tramites/nuevo" + ("?rehab=1" if post.get("rehab") else ""), error=_msg(e))
        msg = _("Rehabilitación registrada: %s") if proc.is_rehab else _("Trámite registrado: %s")
        if post.get("origen") in ("renovaciones", "aniversarios"):
            return self._back("/equipo/%s" % post["origen"], ok=msg % "%s · %s" % (proc.display_name, proc.policy_number or proc.partner_id.name or ""))
        return self._back("/equipo/tramites/%s" % proc.id, ok=msg % "%s · %s" % (proc.display_name, proc.policy_number or proc.partner_id.name or ""))

    @http.route(["/equipo/tramites/<int:proc_id>/editar"], type="http", auth="user", website=True, methods=["GET"])
    def team_procedure_edit(self, proc_id, **kw):
        if redirect := self._guard("rehab"):
            return redirect
        try:
            proc = self._svc()._record("procedure", proc_id)
        except ERRORS:
            return request.redirect("/equipo/tramites")
        return self._procedure_form(proc)

    @http.route(["/equipo/tramites/<int:proc_id>/editar"], type="http", auth="user", website=True, methods=["POST"])
    def team_procedure_save(self, proc_id, **post):
        url = "/equipo/tramites/%s" % proc_id
        try:
            self._svc().procedure_update(proc_id, self._post_with_tags(), self._files())
        except ERRORS as e:
            return self._back(url + "/editar", error=_msg(e))
        return self._back(url, ok=_("Trámite actualizado."))

    @http.route(["/equipo/tramites/<int:proc_id>/eliminar"], type="http", auth="user", website=True, methods=["POST"])
    def team_procedure_delete(self, proc_id, **post):
        try:
            name = self._svc().procedure_delete(proc_id)
        except ERRORS as e:
            return self._back("/equipo/tramites/%s" % proc_id, error=_msg(e))
        home = "/equipo/tramites" if request.env.user._ins_portal_can("procedure") else "/equipo/cobranza"
        return self._back(home, ok=_("Eliminado: %s") % name)

    @http.route(["/equipo/tramites/<int:proc_id>"], type="http", auth="user", website=True)
    def team_procedure(self, proc_id, **kw):
        if redirect := self._guard("rehab"):
            return redirect
        try:
            proc = self._svc()._record("procedure", proc_id)
        except ERRORS:
            return request.redirect("/equipo/tramites" if request.env.user._ins_portal_can("procedure") else "/equipo/cobranza")
        return self._render("insurance_management.team_procedure", self._proc_page(proc), proc=proc,
                            timeline=self._svc().timeline(proc))

    @http.route(["/equipo/tramites/<int:proc_id>/estado"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_procedure_move(self, proc_id, state=None, **post):
        url = "/equipo/tramites/%s" % proc_id
        try:
            self._svc().procedure_move(proc_id, state, post)
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=_("Trámite actualizado."))

    # ------------------------------------------------------------------ siniestros
    @http.route(["/equipo/siniestros"], type="http", auth="user", website=True)
    def team_claims(self, modo=None, **kw):
        if redirect := self._guard("claim"):
            return redirect
        return self._render("insurance_management.team_claims", "hospital" if modo == "pd" else "claim",
                            columns=self._svc().claim_board(self._scope(), modo), mode=modo or "")

    @http.route(["/equipo/siniestros/nuevo"], type="http", auth="user", website=True, methods=["GET"])
    def team_claim_new(self, **kw):
        if redirect := self._guard("claim"):
            return redirect
        svc = self._svc()
        mode = kw.get("modo") or ""
        return self._render("insurance_management.team_claim_new", "hospital" if mode == "pd" else "claim",
                            cat=svc.catalogs(), policies=svc.policy_choices("claim"), mode=mode, claim=None)

    @http.route(["/equipo/siniestros/nuevo"], type="http", auth="user", website=True, methods=["POST"])
    def team_claim_create(self, **post):
        if redirect := self._guard("claim"):
            return redirect
        try:
            claim = self._svc().claim_create(post, self._files())
        except ERRORS as e:
            return self._back("/equipo/siniestros/nuevo" + ("?modo=pd" if post.get("modo") == "pd" else ""),
                              error=_msg(e))
        msg = _("Hospitalización registrada: %s") if self._claim_mode(claim) == "pd" else _("Siniestro registrado: %s")
        return self._back("/equipo/siniestros/%s" % claim.id, ok=msg % claim.display_name)

    @http.route(["/equipo/siniestros/<int:claim_id>/editar"], type="http", auth="user", website=True, methods=["GET"])
    def team_claim_edit(self, claim_id, **kw):
        if redirect := self._guard("claim"):
            return redirect
        svc = self._svc()
        try:
            claim = svc._record("claim", claim_id)
        except ERRORS:
            return request.redirect("/equipo/siniestros")
        mode = self._claim_mode(claim)
        return self._render("insurance_management.team_claim_new", "hospital" if mode == "pd" else "claim",
                            cat=svc.catalogs(), claim=claim, mode=mode)

    @http.route(["/equipo/siniestros/<int:claim_id>/editar"], type="http", auth="user", website=True, methods=["POST"])
    def team_claim_save(self, claim_id, **post):
        url = "/equipo/siniestros/%s" % claim_id
        try:
            self._svc().claim_update(claim_id, post, self._files())
        except ERRORS as e:
            return self._back(url + "/editar", error=_msg(e))
        return self._back(url, ok=_("Cambios guardados."))

    @http.route(["/equipo/siniestros/<int:claim_id>/eliminar"], type="http", auth="user", website=True, methods=["POST"])
    def team_claim_delete(self, claim_id, **post):
        try:
            svc = self._svc()
            mode = self._claim_mode(svc._record("claim", claim_id))
            name = svc.claim_delete(claim_id)
        except ERRORS as e:
            return self._back("/equipo/siniestros/%s" % claim_id, error=_msg(e))
        if mode == "pd":
            return self._back("/equipo/siniestros?modo=pd", ok=_("Hospitalización eliminada: %s") % name)
        return self._back("/equipo/siniestros", ok=_("Siniestro eliminado: %s") % name)

    @staticmethod
    def _claim_mode(claim):
        """«pd» cuando es hospitalización / programación (pago directo): se muestra dentro de ese apartado."""
        return "pd" if claim.claim_type_id.code == "PD" else ""

    @http.route(["/equipo/siniestros/<int:claim_id>"], type="http", auth="user", website=True)
    def team_claim(self, claim_id, **kw):
        if redirect := self._guard("claim"):
            return redirect
        try:
            claim = self._svc()._record("claim", claim_id)
        except ERRORS:
            return request.redirect("/equipo/siniestros")
        mode = self._claim_mode(claim)
        return self._render("insurance_management.team_claim", "hospital" if mode == "pd" else "claim",
                            claim=claim, mode=mode, timeline=self._svc().timeline(claim))

    @http.route(["/equipo/siniestros/<int:claim_id>/accion/<string:action>"], type="http", auth="user",
                website=True, methods=["POST"])
    def team_claim_action(self, claim_id, action, **post):
        url = "/equipo/siniestros/%s" % claim_id
        try:
            self._svc().claim_action(claim_id, action, post)
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=_("Siniestro actualizado."))

    @http.route(["/equipo/siniestros/<int:claim_id>/documento/<int:document_id>"], type="http", auth="user",
                website=True, methods=["POST"])
    def team_claim_document(self, claim_id, document_id, signed=None, **post):
        url = "/equipo/siniestros/%s" % claim_id
        try:
            self._svc().claim_document_upload(claim_id, document_id, request.httprequest.files.get("file"),
                                              bool(signed))
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=_("Documento cargado."))

    # ------------------------------------------------------------------ cobranza por ramo → categoría → producto
    @http.route(["/equipo/cobranza", "/equipo/cobranza/r/<int:node_id>"], type="http", auth="user", website=True)
    def team_coll_nodes(self, node_id=None, q=None, filtro=None, **kw):
        if redirect := self._guard("collection"):
            return redirect
        svc = self._svc()
        node, children, trail = svc.coll_nav(node_id)
        values = {"node": node, "children": children, "trail": trail, "q": q or "", "filtro": filtro or "", "cols": None}
        if node and not children or q or filtro:
            values["cols"] = svc.coll_policies(node, q, filtro)
            values["status_labels"] = dict(request.env["insurance.policy"]._fields["coll_status"].selection)
            values["notice_labels"] = dict(request.env["insurance.policy"]._fields["coll_notice_state"].selection)
            values["freq_labels"] = dict(request.env["insurance.policy"]._fields["premium_type"]._description_selection(request.env))
            values["today"] = svc.today()
        if not node and not q and not filtro:
            values["rehab_columns"] = svc.rehab_board(self._scope(svc))
        return self._render("insurance_management.team_coll_board", "collection", **values)

    @http.route(["/equipo/cobranza/p/<int:policy_id>/whatsapp"], type="http", auth="user", website=True)
    def team_coll_whatsapp(self, policy_id, back=None, **kw):
        try:
            url = self._svc().coll_whatsapp(policy_id)
        except ERRORS as e:
            return self._back(back or "/equipo/cobranza", error=_msg(e))
        if not url:
            return self._back(back or "/equipo/cobranza", error=_("El cliente no tiene teléfono (pendiente de captura)."))
        return request.redirect(url, local=False)

    @http.route(["/equipo/cobranza/p/<int:policy_id>/<string:op>"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_coll_op(self, policy_id, op, back=None, **post):
        back = back if (back or "").startswith("/equipo/") else "/equipo/cobranza"
        try:
            msg = self._svc().coll_op(policy_id, op, post)
        except ERRORS as e:
            return self._back(back, error=_msg(e))
        return self._back(back, ok=msg)

    # ------------------------------------------------------------------ recibos / cobranza del portal SMNYL
    @http.route(["/equipo/cobranza/seguros-monterrey"], type="http", auth="user", website=True,
                methods=["GET", "POST"])
    def team_coll_smnyl(self, **post):
        if redirect := self._guard("collection"):
            return redirect
        result = None
        if request.httprequest.method == "POST":
            from markupsafe import Markup
            files = [(u.filename, u.read()) for u in request.httprequest.files.getlist("files")]
            files = [(n, d) for n, d in files if d]
            try:
                counts, missing, cartera_html = request.env["insurance.smnyl.receipt"].sudo().import_files(files)
            except UserError as err:
                return self._back("/equipo/cobranza/seguros-monterrey", error=str(err))
            if not counts["rows"] and not cartera_html:
                return self._back("/equipo/cobranza/seguros-monterrey",
                                  error=_("No reconocí los archivos: sube los .csv que descarga el script o la página guardada del portal."))
            result = {"counts": counts, "missing": missing, "cartera": Markup(cartera_html) if cartera_html else ""}
        base = request.httprequest.host_url.rstrip("/")
        script_url = base + "/insurance_management/static/smnyl/descargar_recibos_smnyl.js"
        bookmarklet = ("javascript:(()=>{var s=document.createElement('script');s.src='%s?v='+Date.now();"
                       "document.body.appendChild(s);})();" % script_url)
        last = request.env["insurance.smnyl.receipt"].sudo().search([], order="synced_at desc", limit=1)
        return self._render("insurance_management.team_coll_smnyl", "collection", result=result,
                            bookmarklet=bookmarklet, script_url=script_url, last_sync=last.synced_at,
                            cartera_url=base + "/insurance_management/static/smnyl/descargar_cartera_smnyl.js")

    # ------------------------------------------------------------------ cobranza por cuotas (vista anterior)
    @http.route(["/equipo/cobranza/cuotas"], type="http", auth="user", website=True)
    def team_collection(self, vista="pending", q=None, **kw):
        if redirect := self._guard("collection"):
            return redirect
        lines, totals, counts = self._svc().collection_list(vista, q)
        Line = request.env["insurance.installment"]
        channel_labels = dict(Line._fields["collection_channel"]._description_selection(request.env))
        return self._render("insurance_management.team_collection", "collection", lines=lines, totals=totals,
                            counts=counts, view=vista, q=q or "", channel_labels=channel_labels)

    @http.route(["/equipo/cobranza/<int:line_id>/pago"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_collection_pay(self, line_id, back_vista=None, **post):
        try:
            line = self._svc().collection_pay(line_id, post)
        except ERRORS as e:
            return self._back("/equipo/cobranza/cuotas", error=_msg(e), vista=back_vista)
        return self._back("/equipo/cobranza/cuotas", ok=_("Pago registrado: %s") % line.name, vista=back_vista)

    @http.route(["/equipo/cobranza/<int:line_id>/correo"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_collection_email(self, line_id, back_vista=None, **post):
        try:
            self._svc().collection_email(line_id)
        except ERRORS as e:
            return self._back("/equipo/cobranza/cuotas", error=_msg(e), vista=back_vista)
        return self._back("/equipo/cobranza/cuotas", ok=_("Recordatorio enviado por correo."), vista=back_vista)

    @http.route(["/equipo/registrar-whatsapp"], type="http", auth="user", website=True, methods=["POST"])
    def team_log_whatsapp(self, ref=None, text=None, **kw):
        """El portal avisa (en segundo plano) que se abrió un WhatsApp con mensaje: queda en el chatter."""
        try:
            self._svc().log_whatsapp(ref, text)
        except ERRORS:
            pass
        return request.make_response("ok", headers=[("Content-Type", "text/plain")])

    @http.route(["/equipo/cobranza/<int:line_id>/whatsapp"], type="http", auth="user", website=True)
    def team_collection_whatsapp(self, line_id, **kw):
        svc = self._svc()
        try:
            line = svc.collection_log_whatsapp(line_id)
        except ERRORS as e:
            return self._back("/equipo/cobranza/cuotas", error=_msg(e))
        link = svc.wa_link(line.partner_id, svc.collection_reminder_text(line))
        if not link:
            return self._back("/equipo/cobranza/cuotas", error=_("El cliente no tiene teléfono."))
        return request.redirect(link, local=False)

    # ------------------------------------------------------------------ renovaciones (GMM) y aniversarios (vida)
    @http.route(["/equipo/renovaciones", "/equipo/aniversarios"], type="http", auth="user", website=True)
    def team_followups(self, q=None, **kw):
        block = "renewal" if request.httprequest.path.rstrip("/").endswith("renovaciones") else "anniversary"
        if redirect := self._guard(block):
            return redirect
        svc = self._svc()
        if block == "renewal":
            rows = [{"policy": p, "date": p.end_date, "days": (p.end_date - svc.today()).days if p.end_date else 0,
                     "followup": p.renewal_followup} for p in svc.renewal_policies(search=q)]
        else:
            rows = svc.anniversary_rows(search=q)
        procs = svc.followup_procedures([r["policy"] for r in rows]) if rows else {}
        return self._render("insurance_management.team_followups", block, rows=rows, block=block, q=q or "",
                            open_procs=procs, **self._log_values())

    @http.route(["/equipo/renovaciones/<int:policy_id>/registro", "/equipo/aniversarios/<int:policy_id>/registro"],
                type="http", auth="user", website=True, methods=["POST"])
    def team_followup_log(self, policy_id, **kw):
        slug = request.httprequest.path.split("/")[2]
        block = SLUGS.get(slug)
        if block not in ("renewal", "anniversary"):
            raise request.not_found()
        url = "/equipo/" + slug
        svc = self._svc()
        try:
            policy = svc.followup_policy(block, policy_id)
            svc.log_progress(self._post_with_tags(), policy=policy,
                             followup_field="renewal_followup" if block == "renewal" else "anniversary_followup")
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=_("Avance guardado: %s") % policy.partner_id.name)

    # ------------------------------------------------------------------ CRM
    @http.route(["/equipo/crm"], type="http", auth="user", website=True)
    def team_crm(self, **kw):
        if redirect := self._guard("crm"):
            return redirect
        svc = self._svc()
        return self._render("insurance_management.team_crm", "crm", columns=svc.crm_board(self._scope()),
                            activities=svc.day_activities(crm_only=True, scope=self._scope()), **self._log_values())

    @http.route(["/equipo/crm/nuevo"], type="http", auth="user", website=True, methods=["GET"])
    def team_crm_new(self, **kw):
        if redirect := self._guard("crm"):
            return redirect
        return self._render("insurance_management.team_crm_new", "crm", cat=self._svc().catalogs(),
                            **self._log_values())

    @http.route(["/equipo/crm/nuevo"], type="http", auth="user", website=True, methods=["POST"])
    def team_crm_create(self, **post):
        if redirect := self._guard("crm"):
            return redirect
        try:
            lead = self._svc().crm_create(self._post_with_tags())
        except ERRORS as e:
            return self._back("/equipo/crm/nuevo", error=_msg(e))
        return self._back("/equipo/crm/%s" % lead.id, ok=_("Prospecto registrado."))

    @http.route(["/equipo/crm/<int:lead_id>"], type="http", auth="user", website=True)
    def team_crm_lead(self, lead_id, **kw):
        if redirect := self._guard("crm"):
            return redirect
        svc = self._svc()
        try:
            lead = svc._record("crm", lead_id)
        except ERRORS:
            return request.redirect("/equipo/crm")
        return self._render("insurance_management.team_crm_lead", "crm", lead=lead, cat=svc.catalogs(),
                            stages=svc._crm_stages(), rows=svc.lead_timeline(lead),
                            lost_stage=svc._crm_named("lost"), **self._log_values())

    @http.route(["/equipo/crm/<int:lead_id>/<string:op>"], type="http", auth="user", website=True,
                methods=["POST"])
    def team_crm_op(self, lead_id, op, **post):
        svc = self._svc()
        url = "/equipo/crm/%s" % lead_id
        try:
            if op == "etapa":
                svc.crm_move(lead_id, post.get("stage"), post)
                ok = _("Etapa actualizada.")
            elif op == "datos":
                svc.crm_update(lead_id, post)
                ok = _("Datos guardados.")
            elif op == "cita":
                svc.crm_schedule(lead_id, post)
                ok = _("Cita agendada.")
            elif op == "eliminar":
                name = svc.crm_delete(lead_id, post.get("reason"))
                return self._back("/equipo/crm", ok=_("Prospecto eliminado: %s") % name)
            elif op == "seguimiento":
                lead = svc._record("crm", lead_id)
                nxt = svc.log_progress(self._post_with_tags(), lead=lead)
                ok = _("Seguimiento guardado.") + (" " + _("Actividad agendada.") if nxt else "")
            elif op == "solicitud":
                files = {k: self._files(k) for k in ("address_files", "prev_files", "payment_files")}
                lead = svc.crm_request(lead_id, post, files)
                ok = _("Expediente guardado.") + (
                    " " + _("¡Completo! Emisión ya puede iniciar.") if lead.req_complete
                    else " " + _("Falta: %s") % lead.req_missing)
                return self._back(url, ok=ok)
            elif op == "quitar-archivo":
                svc.crm_request_remove(lead_id, post.get("attachment_id"))
                return self._back(url, ok=_("Archivo quitado."))
            elif op == "emision":
                policy = svc.crm_to_emission(lead_id)
                if request.env.user._ins_portal_can("emission"):
                    return self._back("/equipo/emisiones/%s" % policy.id, ok=_("Enviado a emisión."))
                ok = _("Enviado a emisión: %s") % policy.display_name
            else:
                return request.redirect(url)
        except ERRORS as e:
            return self._back(url, error=_msg(e))
        return self._back(url, ok=ok)
