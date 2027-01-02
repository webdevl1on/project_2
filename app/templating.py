"""Shared Jinja setup; routers do not import each other for templates."""
from fastapi.templating import Jinja2Templates
from app.date_fields import BIRTH_DATE, DATE_FIELDS
from app.profile_records import LABELS as PROFILE_LABELS, TABS as PROFILE_TABS, category as profile_category
from app.utils.date_utils import register_date_globals

def security_context(request):
    def allowed(category,action='read',**scope):
        user=getattr(request.state,'authenticated_user',None)
        if user is None:return False
        if user.role=='admin':return True
        e=getattr(request.state,'access_evaluator',None)
        return bool(e and e.allowed(category,action,**scope))
    e=getattr(request.state,'access_evaluator',None)
    user=getattr(request.state,'authenticated_user',None)
    # Navigation metadata only: reuse the evaluator's existing read decision for real units.
    org_visible=bool(user and (user.role=='admin' or e and (e.allowed('organization') or any(e.allowed('organization',unit_id=key) for key in e.states))))
    return {'acl_allow':allowed,'acl_manage':bool(e and e.can_manage_rules),'security_csrf':getattr(request.state,'csrf_token',''),
            'security_user':user,'ui_org_visible':org_visible,'ui_device_crl':device_crl_notice(request,user)}


def device_crl_notice(request,user):
    # Only the TLS listener of app.serve puts the verified DeviceTrust into the ASGI scope.
    from app.security.device_tls import SCOPE_TRUST
    trust=request.scope.get(SCOPE_TRUST)
    if trust is None or user is None or user.role not in ('master','admin') or not trust.renewal_due:return None
    days=trust.days_left()
    return {'next_update':trust.next_update,'days_left':days,'critical':days<7}


templates = Jinja2Templates(directory="app/templates", context_processors=[security_context])
register_date_globals(templates.env)
templates.env.globals["birth_date_field"] = BIRTH_DATE.metadata()
templates.env.globals.update(
    profile_tabs=PROFILE_TABS,
    profile_tab_labels=[(key, label) for key, label, _ in PROFILE_TABS],
    profile_labels=PROFILE_LABELS,
    profile_category=profile_category,
)
templates.env.globals["rank_order_date_field"] = DATE_FIELDS["rank.rank_order_date"].metadata()
