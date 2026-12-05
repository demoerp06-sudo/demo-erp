"""Celery application configuration for Demo ERP background workers."""
import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("demo_erp")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
