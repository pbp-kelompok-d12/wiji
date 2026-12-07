"""Endpoint DRF Bersama: masuk, daftar, keluar, sama data akun buat HP di bawah /api/v1/auth/.
Daftar endpoint-nya ada di docs/WORK-PLAN.md repo wiji-mobile.
"""
from django.urls import path

from . import api_views

app_name = 'accounts_api'

urlpatterns = [
    path('auth/login/', api_views.masuk, name='masuk'),
    path('auth/register/', api_views.daftar, name='daftar'),
    path('auth/logout/', api_views.keluar, name='keluar'),
    path('auth/me/', api_views.akun_saya, name='akun_saya'),
]
