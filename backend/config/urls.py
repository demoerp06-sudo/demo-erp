from django.urls import re_path
from core.dispatch import api_entry, uploads_entry, spa_entry

urlpatterns = [
    re_path(r'^api(?P<rest>/.*)?$', api_entry),
    re_path(r'^uploads/(?P<rest>.+)$', uploads_entry),
    re_path(r'^(?P<rest>.*)$', spa_entry),
]
