from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "TPLI Studio admin"
admin.site.site_title = "TPLI Studio"
admin.site.index_title = "Settings, rates, templates and logins"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("studio.urls")),
]
