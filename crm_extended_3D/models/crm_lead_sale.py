"""Una sola cotización: el portal y la cotización de Odoo salen del mismo cálculo.

- Términos de pago elegidos en el trabajo (se copian a la cotización de Odoo).
- «Nueva cotización» crea la orden con el precio exacto del trabajo (sin redondeo).
- El portal calcula subtotal, IVA y total con los mismos impuestos que Odoo.
"""

from odoo import Command, _, api, fields, models
from odoo.tools import html2plaintext, is_html_empty

SERVICE_PRODUCT_CODE = "CREART-3D"
SERVICE_PRODUCT_NAME = "Servicio de diseño e impresión 3D"
OPEN_ORDER_STATES = ("draft", "sent")


class CrmLeadSale(models.Model):
    _inherit = "crm.lead"

    def _default_creart_payment_term(self):
        return self.env.ref("crm_extended_3D.payment_term_creart_50_50", raise_if_not_found=False)

    payment_term_id = fields.Many2one(
        "account.payment.term", string="Términos de pago",
        default=_default_creart_payment_term,
        help="Se usa en la cotización del portal y en la cotización de Odoo.",
    )

    # ------------------------------------------------------------------
    # Datos comunes de la cotización
    # ------------------------------------------------------------------
    @api.model
    def _creart_service_product(self):
        """Producto de la línea de cotización: «Servicio de diseño e impresión 3D»."""
        Product = self.env["product.product"].sudo()
        product = Product.search([("default_code", "=", SERVICE_PRODUCT_CODE)], limit=1)
        if not product:
            product = Product.search(
                [("name", "=ilike", SERVICE_PRODUCT_NAME), ("sale_ok", "=", True)], limit=1)
        if not product:
            product = Product.create({
                "name": SERVICE_PRODUCT_NAME,
                "default_code": SERVICE_PRODUCT_CODE,
                "type": "service",
                "sale_ok": True,
                "purchase_ok": False,
                "list_price": 0.0,
            })
        return product

    def _creart_quote_line(self):
        """Cantidad, precio unitario exacto y descripción de la línea."""
        self.ensure_one()
        product = self._creart_service_product()
        qty = self._effective_piece_count() or 1
        price = 0.0 if self.creart_no_charge else (self.selected_unit_price or 0.0)
        if not price and not self.creart_no_charge and self.expected_revenue:
            price = round(self.expected_revenue / qty, 2)
        return {
            "product": product,
            "qty": qty,
            "price_unit": price,
            "name": "%s\n%s" % (product.name, self.name or ""),
        }

    def _creart_quote_taxes(self, product=None):
        product = product or self._creart_service_product()
        company = self.company_id or self.env.company
        return product.taxes_id.filtered(lambda t: t.company_id in (company, company.root_id))

    def _creart_quote_amounts(self):
        """Subtotal, IVA y total con los impuestos del producto, igual que Odoo."""
        self.ensure_one()
        line = self._creart_quote_line()
        currency = (self.company_id or self.env.company).currency_id
        taxes = self._creart_quote_taxes(line["product"])
        if taxes:
            res = taxes.compute_all(line["price_unit"], currency, line["qty"],
                                    product=line["product"], partner=self.partner_id)
            subtotal, total = res["total_excluded"], res["total_included"]
            tax_pct = sum(t.amount for t in taxes if t.amount_type == "percent")
        else:
            subtotal = currency.round(line["price_unit"] * line["qty"])
            total = subtotal
            tax_pct = 0.0
        return {
            "qty": line["qty"], "unit": line["price_unit"], "subtotal": subtotal,
            "tax": total - subtotal, "tax_pct": tax_pct, "total": total,
        }

    def _creart_payment_term_text(self):
        """Texto de términos de pago: el mismo que imprime la cotización de Odoo."""
        self.ensure_one()
        term = self.payment_term_id
        if not term:
            return ""
        if term.note and not is_html_empty(term.note):
            return html2plaintext(term.note).strip()
        return term.name or ""

    def _creart_advance_amount(self, total):
        """Anticipo según el primer tramo de los términos de pago (50% si no hay)."""
        self.ensure_one()
        first = self.payment_term_id.line_ids.sorted(lambda l: (l.nb_days, l.id))[:1]
        if first and first.value == "percent":
            return round(total * first.value_amount / 100.0, 2)
        if first and first.value == "fixed":
            return min(first.value_amount, total)
        return round(total * 0.5, 2)

    # ------------------------------------------------------------------
    # Cotización de Odoo (sale.order)
    # ------------------------------------------------------------------
    def _creart_has_quote_price(self):
        self.ensure_one()
        return bool(self.selected_total_price or self.creart_no_charge or self.expected_revenue)

    def _creart_order_line_vals(self):
        line = self._creart_quote_line()
        return {
            "product_id": line["product"].id,
            "name": line["name"],
            "product_uom_qty": line["qty"],
            "price_unit": line["price_unit"],
            "tax_ids": [Command.set(self._creart_quote_taxes(line["product"]).ids)],
        }

    def action_new_quotation(self):
        """Crea la cotización con el precio, cantidad y términos del trabajo."""
        self.ensure_one()
        if not self._creart_has_quote_price():
            action = super().action_new_quotation()
            if self.payment_term_id:
                action["context"]["default_payment_term_id"] = self.payment_term_id.id
            return action
        ctx = self._prepare_opportunity_quotation_context()
        vals = {key[len("default_"):]: value for key, value in ctx.items() if key.startswith("default_")}
        vals = {k: v for k, v in vals.items() if v and k in self.env["sale.order"]._fields}
        vals["order_line"] = [Command.create(self._creart_order_line_vals())]
        if self.payment_term_id:
            vals["payment_term_id"] = self.payment_term_id.id
        order = self.env["sale.order"].create(vals)
        return {
            "type": "ir.actions.act_window",
            "res_model": "sale.order",
            "res_id": order.id,
            "views": [(self.env.ref("sale.view_order_form").id, "form")],
            "target": "current",
        }

    def _creart_sync_open_quotations(self):
        """Actualiza las cotizaciones abiertas (borrador/enviada) con el precio vigente."""
        for lead in self:
            orders = lead.order_ids.filtered(lambda o: o.state in OPEN_ORDER_STATES)
            if not orders or not lead._creart_has_quote_price():
                continue
            product = lead._creart_service_product()
            line_vals = lead._creart_order_line_vals()
            for order in orders:
                vals = {}
                if lead.payment_term_id and order.payment_term_id != lead.payment_term_id:
                    vals["payment_term_id"] = lead.payment_term_id.id
                lines = order.order_line.filtered(lambda l: l.product_id == product)
                if len(lines) == 1:
                    vals["order_line"] = [Command.update(lines.id, {
                        "product_uom_qty": line_vals["product_uom_qty"],
                        "price_unit": line_vals["price_unit"],
                    })]
                if vals:
                    order.write(vals)
                    order.message_post(body=_("Precio y términos actualizados desde el trabajo %s.", lead.name))
        return True
