from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import User

from .models import Lahan, ManagementGoal


class LandApiV1Tests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.owner = User.objects.create_user(
            username='owner-api',
            password='rahasia123',
            role='owner',
        )
        self.other_owner = User.objects.create_user(
            username='other-api',
            password='rahasia123',
            role='owner',
        )
        self.officer = User.objects.create_user(
            username='officer-api',
            password='rahasia123',
            role='officer',
        )
        self.goal = ManagementGoal.objects.create(
            nama='Pemulihan tanah',
            slug='pemulihan-tanah',
            aktif=True,
        )
        self.lahan = Lahan.objects.create(
            owner=self.owner,
            nama='Kebun API',
            alamat='Dramaga, Bogor',
            latitude=Decimal('-6.550000'),
            longitude=Decimal('106.750000'),
            luas_m2=Decimal('250.00'),
            penggunaan=Lahan.Penggunaan.KEBUN,
        )
        self.lahan.tujuan.add(self.goal)
        self.other_land = Lahan.objects.create(
            owner=self.other_owner,
            nama='Sawah Orang Lain',
            alamat='Ciampea, Bogor',
        )

    def login_owner(self):
        self.client.force_authenticate(user=self.owner)

    def test_list_hanya_menampilkan_lahan_pemilik(self):
        self.login_owner()
        response = self.client.get('/api/v1/lahan/')

        self.assertEqual(response.status_code, 200)
        names = [item['nama'] for item in response.data]
        self.assertIn('Kebun API', names)
        self.assertNotIn('Sawah Orang Lain', names)

    def test_unauthenticated_ditolak(self):
        response = self.client.get('/api/v1/lahan/')
        self.assertEqual(response.status_code, 403)

    def test_officer_ditolak(self):
        self.client.force_authenticate(user=self.officer)
        response = self.client.get('/api/v1/lahan/')
        self.assertEqual(response.status_code, 403)

    def test_create_draft_dan_detail(self):
        self.login_owner()
        response = self.client.post('/api/v1/lahan/', {'nama': 'Draft API'}, format='json')

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['nama'], 'Draft API')
        self.assertEqual(response.data['status'], 'draft')

        detail = self.client.get(f"/api/v1/lahan/{response.data['id']}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data['nama'], 'Draft API')

    def test_create_dan_update_lahan(self):
        self.login_owner()
        response = self.client.post('/api/v1/lahan/', {
            'nama': 'Lahan Baru',
            'alamat': 'Bogor',
            'latitude': '-6.550000',
            'longitude': '106.750000',
            'luas_m2': '300.50',
            'penggunaan': 'kebun',
            'kondisi': 'Subur',
            'tujuan': [self.goal.pk],
        }, format='json')

        self.assertEqual(response.status_code, 201)
        land_id = response.data['id']

        update = self.client.patch(f'/api/v1/lahan/{land_id}/', {
            'nama': 'Lahan Diperbarui',
        }, format='json')
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.data['nama'], 'Lahan Diperbarui')

    def test_lahan_orang_lain_jadi_404(self):
        self.login_owner()
        response = self.client.get(f'/api/v1/lahan/{self.other_land.pk}/')
        self.assertEqual(response.status_code, 404)

    def test_patch_validasi_koordinat_berpasangan(self):
        self.login_owner()
        response = self.client.patch(f'/api/v1/lahan/{self.lahan.pk}/', {
            'latitude': '-6.550000',
            'longitude': None,
        }, format='json')
        self.assertEqual(response.status_code, 400)

    def test_list_filter_status(self):
        draft = Lahan.objects.create(owner=self.owner, nama='Draft')
        archived = Lahan.objects.create(
            owner=self.owner,
            nama='Arsip',
            alamat='Bogor',
            luas_m2=Decimal('100'),
            penggunaan=Lahan.Penggunaan.KEBUN,
        )
        archived.arsipkan()
        self.login_owner()

        active = self.client.get('/api/v1/lahan/', {'status': 'active'}).data
        draft_list = self.client.get('/api/v1/lahan/', {'status': 'draft'}).data
        archived_list = self.client.get('/api/v1/lahan/', {'status': 'archived'}).data

        self.assertTrue(any(item['id'] == str(self.lahan.pk) for item in active))
        self.assertTrue(any(item['id'] == str(draft.pk) for item in draft_list))
        self.assertTrue(any(item['id'] == str(archived.pk) for item in archived_list))

    def test_arsip_dan_pulihkan_lahan(self):
        self.login_owner()
        archive = self.client.post(f'/api/v1/lahan/{self.lahan.pk}/arsip/')
        self.assertEqual(archive.status_code, 200)
        self.assertTrue(archive.data['diarsipkan'])

        restore = self.client.post(f'/api/v1/lahan/{self.lahan.pk}/pulihkan/')
        self.assertEqual(restore.status_code, 200)
        self.assertFalse(restore.data['diarsipkan'])

    def test_draft_bisa_dihapus_draft_lengkap_tidak(self):
        draft = Lahan.objects.create(owner=self.owner, nama='Draft Hapus')
        self.login_owner()

        deleted = self.client.delete(f'/api/v1/lahan/{draft.pk}/')
        self.assertEqual(deleted.status_code, 204)

        active_deleted = self.client.delete(f'/api/v1/lahan/{self.lahan.pk}/')
        self.assertEqual(active_deleted.status_code, 409)

    def test_daftar_tujuan_hanya_tujuan_aktif(self):
        ManagementGoal.objects.create(
            nama='Tidak aktif',
            slug='tidak-aktif',
            aktif=False,
        )
        self.login_owner()
        response = self.client.get('/api/v1/lahan/tujuan/')

        self.assertEqual(response.status_code, 200)
        slugs = [item['slug'] for item in response.data]
        self.assertIn('pemulihan-tanah', slugs)
        self.assertNotIn('tidak-aktif', slugs)

    @patch('lands.api_views.nominatim')
    def test_cari_lokasi(self, mock_nominatim):
        mock_nominatim.return_value = [{
            'display_name': 'Dramaga, Bogor',
            'lat': '-6.550000',
            'lon': '106.750000',
            'type': 'village',
        }]
        self.login_owner()
        response = self.client.get('/api/v1/lahan/cari-lokasi/', {'q': 'Dramaga'})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data[0]['display_name'], 'Dramaga, Bogor')
