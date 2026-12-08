from datetime import date
from decimal import Decimal

from django.test import TestCase
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from accounts.models import User
from core.models import (
    ContaminantType,
    PlantContaminantCapability,
    PlantReference,
    Tanaman,
)
from lands.models import Lahan, ManagementGoal
from recommendations.models import RecommendationSnapshot
from soil_results.models import HasilPemeriksaan


class KatalogApiV1Tests(TestCase):
    def setUp(self):
        Tanaman.objects.all().delete()
        ContaminantType.objects.all().delete()
        ManagementGoal.objects.all().delete()

        self.client = APIClient()
        self.admin = User.objects.create_user(
            username='admin-katalog',
            password='rahasia123',
            is_staff=True,
        )
        self.owner = User.objects.create_user(
            username='owner-katalog',
            password='rahasia123',
            role='owner',
        )
        self.officer = User.objects.create_user(
            username='officer-katalog',
            password='rahasia123',
            role='officer',
        )

        self.tujuan_pangan = ManagementGoal.objects.create(
            nama='Pangan keluarga',
            slug='pangan-keluarga',
            aktif=True,
        )
        self.tujuan_pulih = ManagementGoal.objects.create(
            nama='Pemulihan tanah tercemar',
            slug='pemulihan-tanah-tercemar',
            aktif=True,
        )

        self.pb = ContaminantType.objects.create(
            nama='Timbal (Pb)',
            deskripsi='Logam berat berbahaya.',
        )
        self.cd = ContaminantType.objects.create(
            nama='Kadmium (Cd)',
            deskripsi='Logam berat dari limbah industri.',
        )

        self.umum = Tanaman.objects.create(
            nama='Bayam',
            nama_latin='Amaranthus tricolor',
            fungsi='Pangan keluarga: sayuran daun',
            deskripsi='Sayuran daun cepat panen.',
            kondisi_pertumbuhan='pH 6.0 - 7.0, tanah gembur.',
            tersedia_di_indonesia=True,
        )
        self.umum.tujuan_pengelolaan.add(self.tujuan_pangan)

        self.fito = Tanaman.objects.create(
            nama='Akar wangi',
            nama_latin='Chrysopogon zizanioides',
            fungsi='Menyerap logam berat dan menahan erosi',
            deskripsi='Rumput berakar dalam untuk fitoremediasi.',
            kondisi_pertumbuhan='pH 5.0 - 8.0, tahan kering.',
            kontaminan_ditangani='Timbal (Pb), Kadmium (Cd)',
            tersedia_di_indonesia=True,
            risiko_penggunaan='Jangan dikonsumsi setelah menyerap logam berat.',
            sumber_penelitian='FAO EcoCrop',
        )
        self.fito.tujuan_pengelolaan.add(self.tujuan_pulih)

        PlantContaminantCapability.objects.create(
            tanaman=self.fito,
            kontaminan=self.pb,
            tingkat_efektivitas='Tinggi',
            catatan_khusus='Akumulasi kuat pada akar.',
        )
        PlantReference.objects.create(
            tanaman=self.fito,
            sumber_literatur='Truong (2008). Vetiver System Applications.',
            tautan='https://example.org/vetiver',
        )

        self.impor = Tanaman.objects.create(
            nama='Willow',
            nama_latin='Salix alba',
            fungsi='Fitoremediasi iklim sedang',
            deskripsi='Pohon beriklim subtropis.',
            kondisi_pertumbuhan='pH 5.5 - 7.5, tanah basah.',
            kontaminan_ditangani='Kadmium (Cd)',
            tersedia_di_indonesia=False,
        )

        self.arsip = Tanaman.objects.create(
            nama='Tanaman Arsip',
            nama_latin='Archived sp.',
            fungsi='Tidak tampil untuk pengunjung',
            deskripsi='Tanaman yang sudah diarsipkan.',
            kondisi_pertumbuhan='pH 6.0 - 7.0.',
            diarsipkan=True,
        )

    def login_admin_token(self):
        token, _ = Token.objects.get_or_create(user=self.admin)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    # ---- GET /api/v1/tanaman/ ----

    def test_daftar_publik_menyembunyikan_tanaman_diarsipkan(self):
        response = self.client.get('/api/v1/tanaman/')
        self.assertEqual(response.status_code, 200)
        names = [item['nama'] for item in response.data]
        self.assertEqual(names, ['Akar wangi', 'Bayam', 'Willow'])
        self.assertNotIn('Tanaman Arsip', names)

        # Pengunjung mengirim ?arsip=1 tetap tidak boleh melihat arsip.
        response_arsip = self.client.get('/api/v1/tanaman/?arsip=1')
        self.assertEqual(response_arsip.status_code, 200)
        self.assertNotIn(
            'Tanaman Arsip',
            [item['nama'] for item in response_arsip.data],
        )

    def test_filter_pencarian_tujuan_jenis_dan_lokal(self):
        # Cari lewat nama ilmiah
        r_q = self.client.get('/api/v1/tanaman/?q=Chrysopogon')
        self.assertEqual([t['nama'] for t in r_q.data], ['Akar wangi'])

        # Filter tujuan
        r_tujuan = self.client.get('/api/v1/tanaman/?tujuan=pangan-keluarga')
        self.assertEqual([t['nama'] for t in r_tujuan.data], ['Bayam'])

        # Filter jenis umum vs fitoremediasi
        r_umum = self.client.get('/api/v1/tanaman/?jenis=umum')
        self.assertEqual([t['nama'] for t in r_umum.data], ['Bayam'])

        r_fito = self.client.get('/api/v1/tanaman/?jenis=fitoremediasi')
        self.assertEqual([t['nama'] for t in r_fito.data], ['Akar wangi', 'Willow'])

        # Filter tersedia di Indonesia
        r_lokal = self.client.get('/api/v1/tanaman/?jenis=fitoremediasi&lokal=1')
        self.assertEqual([t['nama'] for t in r_lokal.data], ['Akar wangi'])

    def test_admin_bisa_lihat_daftar_arsip(self):
        self.login_admin_token()
        response = self.client.get('/api/v1/tanaman/?arsip=1')
        self.assertEqual(response.status_code, 200)
        self.assertEqual([t['nama'] for t in response.data], ['Tanaman Arsip'])

    # ---- GET /api/v1/tanaman/<id>/ ----

    def test_detail_publik_memuat_kontaminan_dan_referensi(self):
        response = self.client.get(f'/api/v1/tanaman/{self.fito.pk}/')
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(data['nama'], 'Akar wangi')
        self.assertEqual(data['jenis'], 'fitoremediasi')
        self.assertEqual(len(data['kemampuan_kontaminan']), 1)
        self.assertEqual(data['kemampuan_kontaminan'][0]['kontaminan'], 'Timbal (Pb)')
        self.assertEqual(len(data['referensi']), 1)
        self.assertIn('Vetiver', data['referensi'][0]['sumber_literatur'])

    def test_detail_tanaman_arsip_404_untuk_pengunjung_dan_200_untuk_admin(self):
        self.assertEqual(
            self.client.get(f'/api/v1/tanaman/{self.arsip.pk}/').status_code,
            404,
        )

        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.get(f'/api/v1/tanaman/{self.arsip.pk}/').status_code,
            404,
        )

        self.client.force_authenticate(user=self.admin)
        r_admin = self.client.get(f'/api/v1/tanaman/{self.arsip.pk}/')
        self.assertEqual(r_admin.status_code, 200)
        self.assertTrue(r_admin.data['diarsipkan'])

    # ---- POST /api/v1/tanaman/ ----

    def test_tambah_tanaman_ditolak_jika_belum_login_atau_bukan_admin(self):
        payload = {
            'nama': 'Bambu',
            'fungsi': 'Menahan erosi',
            'deskripsi': 'Bambu berumpun kuat.',
            'kondisi_pertumbuhan': 'pH 5.5 - 7.0',
        }
        self.assertEqual(
            self.client.post('/api/v1/tanaman/', payload, format='json').status_code,
            403,
        )

        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.post('/api/v1/tanaman/', payload, format='json').status_code,
            403,
        )

        self.client.force_authenticate(user=self.officer)
        self.assertEqual(
            self.client.post('/api/v1/tanaman/', payload, format='json').status_code,
            403,
        )

    def test_admin_tambah_tanaman_dan_validasi_input(self):
        self.login_admin_token()

        # Input kosong ditolak 400
        r_invalid = self.client.post('/api/v1/tanaman/', {}, format='json')
        self.assertEqual(r_invalid.status_code, 400)
        self.assertIn('nama', r_invalid.data)

        # Tujuan tidak ditemukan ditolak 400
        r_bad_goal = self.client.post(
            '/api/v1/tanaman/',
            {
                'nama': 'Bambu',
                'fungsi': 'Menahan erosi',
                'deskripsi': 'Bambu berumpun kuat.',
                'kondisi_pertumbuhan': 'pH 5.5 - 7.0',
                'tujuan_pengelolaan': ['slug-tidak-ada'],
            },
            format='json',
        )
        self.assertEqual(r_bad_goal.status_code, 400)

        # Input valid berhasil 201
        r_ok = self.client.post(
            '/api/v1/tanaman/',
            {
                'nama': 'Bambu',
                'nama_latin': 'Bambusa vulgaris',
                'fungsi': 'Menahan erosi lereng',
                'deskripsi': 'Bambu berumpun kuat untuk tepi sungai.',
                'kondisi_pertumbuhan': 'pH 5.5 - 7.0, tropis lembap.',
                'tersedia_di_indonesia': True,
                'tujuan_pengelolaan': ['pangan-keluarga'],
            },
            format='json',
        )
        self.assertEqual(r_ok.status_code, 201)
        self.assertEqual(r_ok.data['nama'], 'Bambu')
        self.assertEqual(r_ok.data['jenis'], 'umum')
        self.assertEqual(
            [t['slug'] for t in r_ok.data['tujuan_pengelolaan']],
            ['pangan-keluarga'],
        )

    # ---- PATCH & DELETE /api/v1/tanaman/<id>/ ----

    def test_admin_ubah_dan_hapus_tanaman(self):
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.patch(
                f'/api/v1/tanaman/{self.umum.pk}/',
                {'nama': 'Bayam Hijau'},
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.delete(f'/api/v1/tanaman/{self.umum.pk}/').status_code,
            403,
        )

        self.client.force_authenticate(user=self.admin)
        r_patch = self.client.patch(
            f'/api/v1/tanaman/{self.umum.pk}/',
            {'nama': 'Bayam Hijau', 'kontaminan_ditangani': 'Seng (Zn)'},
            format='json',
        )
        self.assertEqual(r_patch.status_code, 200)
        self.assertEqual(r_patch.data['nama'], 'Bayam Hijau')
        self.assertEqual(r_patch.data['jenis'], 'fitoremediasi')

        r_del = self.client.delete(f'/api/v1/tanaman/{self.umum.pk}/')
        self.assertEqual(r_del.status_code, 204)
        self.assertFalse(Tanaman.objects.filter(pk=self.umum.pk).exists())

    def test_hapus_tanaman_ditolak_jika_sudah_dipakai_rekomendasi(self):
        lahan = Lahan.objects.create(
            owner=self.owner,
            nama='Lahan Uji',
            alamat='Bogor',
            latitude=Decimal('-6.550000'),
            longitude=Decimal('106.750000'),
            luas_m2=Decimal('100.00'),
        )
        hasil = HasilPemeriksaan.objects.create(
            lahan=lahan,
            asal=HasilPemeriksaan.Asal.MANDIRI,
            status_hasil=HasilPemeriksaan.StatusHasil.FINAL,
            tanggal_pemeriksaan=date(2026, 10, 1),
            ph=Decimal('6.5'),
        )
        RecommendationSnapshot.objects.create(
            lahan=lahan,
            hasil_pemeriksaan=hasil,
            tanaman=self.fito,
            tujuan=self.tujuan_pulih,
            skor=85,
            alasan=['Cocok untuk fitoremediasi'],
            input_snapshot={},
            kelengkapan_data=100,
        )

        self.login_admin_token()
        response = self.client.delete(f'/api/v1/tanaman/{self.fito.pk}/')
        self.assertEqual(response.status_code, 409)
        self.assertIn('sudah dipakai', response.data['detail'])
        self.assertTrue(Tanaman.objects.filter(pk=self.fito.pk).exists())

    # ---- POST /api/v1/tanaman/<id>/arsip/ & pulihkan/ ----

    def test_arsip_dan_pulihkan_tanaman(self):
        # Belum login & bukan admin ditolak
        self.assertEqual(
            self.client.post(f'/api/v1/tanaman/{self.umum.pk}/arsip/').status_code,
            403,
        )
        self.client.force_authenticate(user=self.owner)
        self.assertEqual(
            self.client.post(f'/api/v1/tanaman/{self.umum.pk}/arsip/').status_code,
            403,
        )

        # Method tidak diizinkan
        self.client.force_authenticate(user=self.admin)
        self.assertEqual(
            self.client.get(f'/api/v1/tanaman/{self.umum.pk}/arsip/').status_code,
            405,
        )
        self.assertEqual(
            self.client.get(f'/api/v1/tanaman/{self.umum.pk}/pulihkan/').status_code,
            405,
        )

        # Arsipkan
        r_arsip = self.client.post(f'/api/v1/tanaman/{self.umum.pk}/arsip/')
        self.assertEqual(r_arsip.status_code, 200)
        self.assertTrue(r_arsip.data['diarsipkan'])
        self.assertIsNotNone(r_arsip.data['diarsipkan_pada'])

        # Pulihkan
        r_pulih = self.client.post(f'/api/v1/tanaman/{self.umum.pk}/pulihkan/')
        self.assertEqual(r_pulih.status_code, 200)
        self.assertFalse(r_pulih.data['diarsipkan'])
        self.assertIsNone(r_pulih.data['diarsipkan_pada'])

    # ---- GET /api/v1/jenis-kontaminan/ ----

    def test_jenis_kontaminan_publik_dan_menolak_post(self):
        response = self.client.get('/api/v1/jenis-kontaminan/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [k['nama'] for k in response.data],
            ['Kadmium (Cd)', 'Timbal (Pb)'],
        )

        self.assertEqual(
            self.client.post('/api/v1/jenis-kontaminan/', {'nama': 'Raksa'}).status_code,
            405,
        )


class KatalogSeedApiV1Tests(TestCase):
    """Memastikan data awal katalog (53 tanaman dari migrasi seed) muncul di API publik."""

    def test_minimal_50_tanaman_awal_muncul_tanpa_login(self):
        client = APIClient()
        response = client.get('/api/v1/tanaman/')
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(len(response.data), 50)

        kontaminan = client.get('/api/v1/jenis-kontaminan/')
        self.assertEqual(kontaminan.status_code, 200)
        self.assertGreaterEqual(len(kontaminan.data), 1)
