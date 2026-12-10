from django.apps import AppConfig


class StudioConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "studio"
    verbose_name = "TPLI Studio"

    def ready(self):
        from . import signals, throttle  # noqa: F401  (connects the sign-in and profile handlers)
