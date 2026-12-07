"""Pengaturan Django buat Wiji. Yang rahasia dibaca dari environment atau file .env (nggak ikut di-commit)."""

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / '.env')


def env_list(name, default=''):
    return [item.strip() for item in os.environ.get(name, default).split(',') if item.strip()]


# Key default ini cuma buat lokal. Pas deploy, isi DJANGO_SECRET_KEY.
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'dev-only-insecure-key-change-me')

DEBUG = os.environ.get('DJANGO_DEBUG', 'True') == 'True'

# Default-nya sudah termasuk domain PWS biar website langsung bisa dibuka. Bisa ditimpa lewat env var.
PWS_HOST = 'muhammad-osman-wiji.pws.cs.ui.ac.id'
ALLOWED_HOSTS = env_list('DJANGO_ALLOWED_HOSTS', f'localhost,127.0.0.1,{PWS_HOST}')
# Perlu buat form (login, daftar) lewat HTTPS, kalau nggak kena error CSRF
CSRF_TRUSTED_ORIGINS = env_list('DJANGO_CSRF_TRUSTED_ORIGINS', f'https://{PWS_HOST}')

# Bawaan Django-nya "same-origin": browser nggak ngirim Referer ke situs lain. Server peta OpenStreetMap
# nolak (403) permintaan tanpa Referer, jadi peta lahan jadi kotak "Access blocked".
# Nilai ini cuma ngirim alamat situsnya (bukan alamat halaman lengkap) ke situs lain.
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'

# Aplikasi Flutter yang dijalanin di Chrome (flutter run -d chrome) beda origin sama server ini,
# jadi browser nolak request-nya kalau nggak ada izin CORS. Izinnya cuma buat /api/ dan cuma dari
# localhost (port Flutter web acak tiap jalan). Aplikasi di HP atau emulator nggak kena CORS.
CORS_URLS_REGEX = r'^/api/.*$'
CORS_ALLOWED_ORIGIN_REGEXES = [r'^http://localhost:\d+$', r'^http://127\.0\.0\.1:\d+$']
# Kalau nanti Flutter web-nya di-hosting di tempat lain, tambahin alamatnya lewat env var ini.
CORS_ALLOWED_ORIGINS = env_list('DJANGO_CORS_ALLOWED_ORIGINS')


INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # API buat aplikasi mobile (Django REST Framework, pola Tutorial 07) sama izin CORS-nya
    'rest_framework',
    # Token login buat HP. Tabelnya dibikin otomatis pas `migrate`.
    'rest_framework.authtoken',
    'corsheaders',
    'accounts',
    'core',
    'dashboard',
    'lands',
    'soil_results',
    'recommendations',
    'inspections',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise nyajiin file static (CSS, JS, gambar) di server tanpa Nginx. Harus tepat setelah SecurityMiddleware
    'whitenoise.middleware.WhiteNoiseMiddleware',
    # Harus sebelum CommonMiddleware biar header CORS ikut nempel di semua respons API
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # templates/ isinya base, navbar, footer. Template tiap app ada di <app>/templates/<app>/
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'dashboard.context_processors.sidebar',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Di PWS pakai PostgreSQL. SQLite di sana ikut kehapus tiap deploy (container-nya dibikin ulang),
# jadi semua akun dan data ilang. Kredensialnya diisi di env var PWS, sama kayak Tutorial 1.
# Lokal sama CI nggak ngisi DB_HOST, jadi tetap SQLite.
if os.environ.get('DB_HOST'):
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME'),
            'USER': os.environ.get('DB_USER'),
            'PASSWORD': os.environ.get('DB_PASSWORD'),
            'HOST': os.environ.get('DB_HOST'),
            'PORT': os.environ.get('DB_PORT'),
            'OPTIONS': {
                'options': f"-c search_path={os.environ.get('SCHEMA', 'tugas_kelompok')}",
            },
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }


# User punya kolom role. Jangan diganti lagi setelah migrasi pertama.
AUTH_USER_MODEL = 'accounts.User'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LOGIN_URL = 'accounts:login'
# Habis login masuk ke dashboard, habis logout balik ke landing page.
LOGIN_REDIRECT_URL = 'dashboard:home'
LOGOUT_REDIRECT_URL = 'core:landing'


LANGUAGE_CODE = 'id'

# Biar aturan tanggal ngikut waktu lokal.
TIME_ZONE = 'Asia/Jakarta'
USE_I18N = True
USE_TZ = True


STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# Biar WhiteNoise bisa nyajiin file dari folder static/ langsung, jadi nggak wajib jalanin collectstatic dulu
WHITENOISE_USE_FINDERS = True

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
PRIVATE_MEDIA_ROOT = BASE_DIR / "private_media"

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
