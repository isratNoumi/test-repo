def configure_portal(application):
    from app.web.app import PortalConfiguration

    settings = {"forms_enabled": True, "calendar_enabled": True}
    PortalConfiguration().configure_forms(application, settings)
