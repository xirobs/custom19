from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Todo miembro del equipo ve todas las áreas y lo de todos."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    users = env["res.users"].with_context(active_test=False).search([])
    users.filtered("ins_portal_access")._ins_portal_grant_all()
