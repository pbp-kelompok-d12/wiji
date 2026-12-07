"""Test login dari HP: masuk, daftar, keluar, data akun, dan token kepakai di endpoint lain."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

User = get_user_model()

DATA_DAFTAR = {
    'first_name': 'Sari Rahayu',
    'username': 'sari',
    'email': 'sari@contoh.id',
    'password1': 'tanahsubur123',
    'password2': 'tanahsubur123',
}


class MasukTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pemilik = User.objects.create_user(
            'pemilik', password='rahasia-123', first_name='Sari Rahayu', email='sari@contoh.id'
        )
        cls.petugas = User.objects.create_user('petugas', password='rahasia-123', role='officer')
        cls.admin = User.objects.create_user('admin', password='rahasia-123', is_staff=True)

    def setUp(self):
        self.client = APIClient()

    def masuk(self, username, password='rahasia-123'):
        return self.client.post(
            '/api/v1/auth/login/', {'username': username, 'password': password}, format='json'
        )

    def test_masuk_balikin_token_dan_akun(self):
        response = self.masuk('pemilik')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['token'], Token.objects.get(user=self.pemilik).key)
        self.assertEqual(
            response.data['akun'],
            {
                'id': self.pemilik.pk,
                'username': 'pemilik',
                'nama': 'Sari Rahayu',
                'email': 'sari@contoh.id',
                'peran': 'pemilik',
                'peran_label': 'Pemilik Lahan',
                'inisial': 'SR',
            },
        )

    def test_peran_petugas_dan_admin(self):
        self.assertEqual(self.masuk('petugas').data['akun']['peran'], 'petugas')
        self.assertEqual(self.masuk('admin').data['akun']['peran'], 'admin')

    def test_masuk_dua_kali_dapet_token_yang_sama(self):
        self.assertEqual(self.masuk('pemilik').data['token'], self.masuk('pemilik').data['token'])

    def test_password_salah_ditolak(self):
        response = self.masuk('pemilik', 'salah-123')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.data['non_field_errors'], ['Nama pengguna atau kata sandi salah. Coba lagi.']
        )
        self.assertFalse(Token.objects.exists())

    def test_akun_nonaktif_ditolak(self):
        self.pemilik.is_active = False
        self.pemilik.save()
        self.assertEqual(self.masuk('pemilik').status_code, 400)

    def test_field_kosong_ditolak(self):
        response = self.client.post('/api/v1/auth/login/', {}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('username', response.data)
        self.assertIn('password', response.data)

    def test_cuma_terima_post(self):
        self.assertEqual(self.client.get('/api/v1/auth/login/').status_code, 405)


class DaftarTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def daftar(self, **ubah):
        return self.client.post('/api/v1/auth/register/', {**DATA_DAFTAR, **ubah}, format='json')

    def test_daftar_bikin_akun_pemilik_dan_langsung_dapet_token(self):
        response = self.daftar()
        self.assertEqual(response.status_code, 201)
        user = User.objects.get(username='sari')
        self.assertTrue(user.is_owner)
        self.assertTrue(user.check_password('tanahsubur123'))
        self.assertEqual(response.data['token'], Token.objects.get(user=user).key)
        self.assertEqual(response.data['akun']['peran'], 'pemilik')

    def test_nggak_bisa_daftar_jadi_petugas_atau_admin(self):
        self.daftar(role='officer', is_staff=True)
        user = User.objects.get(username='sari')
        self.assertTrue(user.is_owner)
        self.assertFalse(user.is_staff)

    def test_password_nggak_sama(self):
        response = self.daftar(password2='tanahsubur124')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['password2'], ['Kata sandi tidak sama.'])
        self.assertFalse(User.objects.exists())

    def test_password_tanpa_angka(self):
        response = self.daftar(password1='tanahsubur', password2='tanahsubur')
        self.assertEqual(response.status_code, 400)
        self.assertIn('Kata sandi harus berisi huruf dan angka.', response.data['password1'])

    def test_username_dan_email_udah_dipakai(self):
        User.objects.create_user('sari', email='SARI@contoh.id', password='rahasia-123')
        response = self.daftar()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['username'], ['Nama pengguna ini sudah dipakai.'])
        self.assertEqual(response.data['email'], ['Email ini sudah terdaftar.'])

    def test_field_wajib(self):
        response = self.client.post('/api/v1/auth/register/', {}, format='json')
        self.assertEqual(response.status_code, 400)
        for field in DATA_DAFTAR:
            self.assertIn(field, response.data)


class TokenTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.pemilik = User.objects.create_user('pemilik', password='rahasia-123')

    def setUp(self):
        self.client = APIClient()
        self.token = Token.objects.create(user=self.pemilik)

    def pakai_token(self, key=None):
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {key or self.token.key}')

    def test_akun_saya_pakai_token(self):
        self.pakai_token()
        response = self.client.get('/api/v1/auth/me/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['username'], 'pemilik')

    def test_akun_saya_tanpa_login_ditolak(self):
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 403)

    def test_token_ngawur_ditolak(self):
        self.pakai_token('bukan-token-asli')
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 403)

    def test_keluar_hapus_token(self):
        self.pakai_token()
        self.assertEqual(self.client.post('/api/v1/auth/logout/').status_code, 204)
        self.assertFalse(Token.objects.filter(user=self.pemilik).exists())
        # Token lama udah nggak berlaku.
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 403)

    def test_keluar_tanpa_login_ditolak(self):
        self.assertEqual(self.client.post('/api/v1/auth/logout/').status_code, 403)

    def test_token_jalan_di_endpoint_modul_lain(self):
        # POST pakai token nggak kena cek CSRF, beda sama sesi web.
        self.pakai_token()
        self.assertEqual(self.client.get('/api/v1/pesanan/').status_code, 200)
        response = self.client.post('/api/v1/pesanan/', {}, format='json')
        self.assertEqual(response.status_code, 400)

    def test_sesi_web_tetap_jalan(self):
        self.client.force_login(self.pemilik)
        self.assertEqual(self.client.get('/api/v1/auth/me/').status_code, 200)
