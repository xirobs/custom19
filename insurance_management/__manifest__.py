# -*- coding: utf-8 -*-
{
    "name": "Vive Seguro",
    "version": "19.0.14.0.0",
    "author": "Jhuliana Delgado",
    "maintainer": "Jhuliana Delgado",
    "website": "",
    "category": "Services/Insurance",
    "summary": (
        "Pólizas, carátulas PDF, cobranza en pesos, dólares y UDIS, renovaciones, "
        "agenda del equipo, mensajes a clientes y tablero con metas."
    ),
    "description": """
Gestión de Aseguradoras
=======================

Tablero por sucursal, ofertas, venta de pólizas (individual o familiar),
cobranza y CFDI 4.0, renovación anual, siniestros con consumo de cobertura
y expediente documental en el contacto.

Ver static/description/index.html para la ficha completa.
    """,
    "depends": [
        "base",
        "mail",
        "portal",
        "contacts",
        "crm",
        "calendar",
        "project",
        "account",
        "product",
        "sale",
    ],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "data/product_data.xml",
        "data/insurance_data.xml",
        "data/insurance_offer_data.xml",
        "data/insurance_catalog_data.xml",
        "data/mail_activity_data.xml",
        "data/mail_template_data.xml",
        "data/cron_data.xml",
        "data/insurance_mail_templates.xml",
        "data/insurance_automation_data.xml",
        "data/insurance_team_data.xml",
        "report/insurance_policy_report.xml",
        "report/insurance_policy_templates.xml",
        "views/insurance_company_views.xml",
        "views/insurance_branch_views.xml",
        "views/insurance_offer_views.xml",
        "views/insurance_benefit_views.xml",
        "views/insurance_policy_type_views.xml",
        "views/insurance_scheme_views.xml",
        "views/insurance_agent_views.xml",
        "views/insurance_document_views.xml",
        "wizard/insurance_policy_pdf_import_views.xml",
        "views/insurance_crm_views.xml",
        "views/insurance_policy_views.xml",
        "views/insurance_claim_views.xml",
        "views/insurance_installment_views.xml",
        "views/account_move_views.xml",
        "views/insurance_dashboard_views.xml",
        "views/res_partner_views.xml",
        "views/crm_lead_views.xml",
        "views/menus.xml",
        "views/insurance_board_column_views.xml",
        "wizard/insurance_smnyl_import_views.xml",
        "wizard/insurance_contact_import_views.xml",
        "views/insurance_smnyl_receipt_views.xml",
        "views/insurance_team_views.xml",
        "views/insurance_agency_views.xml",
        "views/insurance_mass_message_views.xml",
        "views/insurance_request_views.xml",
        "data/insurance_collection_nodes.xml",
        "views/insurance_collection_board_views.xml",
        "views/insurance_policy_form_simple.xml",
        "views/website_home_templates.xml",
        "views/team_portal_templates.xml",
    ],
    "demo": [
        "data/insurance_demo.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "insurance_management/static/src/scss/dashboard.scss",
            "insurance_management/static/src/scss/collection_board.scss",
            "insurance_management/static/src/dashboard/insurance_dashboard.scss",
            "insurance_management/static/src/dashboard/insurance_dashboard.js",
            "insurance_management/static/src/dashboard/insurance_dashboard.xml",
        ],
        "web.report_assets_common": [
            "insurance_management/static/src/report/insurance_report.scss",
        ],
        "web.assets_frontend": [
            "insurance_management/static/src/team/team_portal.scss",
            "insurance_management/static/src/site/vive_seguro_site.scss",
            "insurance_management/static/src/team/team_portal.js",
        ],
    },
    "installable": True,
    "application": True,
    "auto_install": False,
    "license": "LGPL-3",
    "post_init_hook": "post_init_hook",
}
