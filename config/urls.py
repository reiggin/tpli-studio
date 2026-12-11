from django.contrib import admin
from django.templatetags.static import static
from django.urls import include, path
from django.views.generic import RedirectView

admin.site.site_header = "TPLI Studio admin"
admin.site.site_title = "TPLI Studio"
admin.site.index_title = "Settings, rates, templates and logins"

urlpatterns = [
    # Browsers ask for these at the site root no matter what the page says.
    path("favicon.ico", RedirectView.as_view(url=static("studio/favicon.ico"), permanent=False)),
    path("apple-touch-icon.png", RedirectView.as_view(url=static("studio/apple-touch-icon.png"), permanent=False)),
    path("apple-touch-icon-precomposed.png", RedirectView.as_view(url=static("studio/apple-touch-icon.png"), permanent=False)),
    path("admin/", admin.site.urls),
    path("", include("studio.urls")),
]
