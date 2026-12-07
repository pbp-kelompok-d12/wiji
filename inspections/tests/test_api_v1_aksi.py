"""Test API DRF Modul B buat aksi pemilik (ubah usulan, batal, jadwal ulang, pilihan lahan)
dan tugas petugas (daftar, detail, majuin status)."""
from datetime import date, timedelta

from rest_framework.test import APITestCase

from ..models import PesananPemeriksaan, RiwayatPesanan
from .helpers import buat_lahan, buat_pemilik, buat_pesanan
from .test_services import buat_petugas

Status = PesananPemeriksaan.Status
URL_PESANAN = '/api/v1/pesanan/'
URL_PILIHAN = '/api/v1/pesanan/pilihan-lahan/'
URL_TUGAS = '/api/v1/tugas/'


def hari(n):
    return date.today() + timedelta(days=n)


class PemilikTestCase(APITestCase):
    def setUp(self):
        self.pemilik = buat_pemilik()
        self.lahan = buat_lahan(self.pemilik, nama='Kebun Cibodas')
        self.petugas = buat_petugas()
        self.client.force_authenticate(self.pemilik)

    def pesanan(self, status=Status.DIAJUKAN, **kwargs):
        data = {'status': status, **kwargs}
        if status not in (Status.DIAJUKAN,):
            data.setdefault('petugas', self.petugas)
        if status in (Status.DIJADWALKAN, Status.SAMPEL_DIAMBIL, Status.DIPROSES):
            data.setdefault('tanggal_final', hari(5))
            data.setdefault('sesi_final', 'pagi')
        return buat_pesanan(self.lahan, **data)

    def url(self, pesanan, aksi=''):
        return f'{URL_PESANAN}{pesanan.pk}/{aksi}'


class PilihanLahanTests(PemilikTestCase):
    def test_lahan_yang_belum_bisa_dipesan_dikasih_alasan(self):
        buat_lahan(self.pemilik, nama='Pekarangan Dramaga')
        buat_lahan(self.pemilik, nama='Sawah Ciampea', latitude=None, longitude=None)
        buat_lahan(self.pemilik, nama='Lahan Arsip', diarsipkan=True)
        buat_lahan(buat_pemilik('dewi'), nama='Lahan Dewi')
        self.pesanan()

        response = self.client.get(URL_PILIHAN)

        self.assertEqual(response.status_code, 200)
        pilihan = {l['nama']: l for l in response.data}
        self.assertEqual(set(pilihan), {'Kebun Cibodas', 'Pekarangan Dramaga', 'Sawah Ciampea'})
        self.assertTrue(pilihan['Pekarangan Dramaga']['bisa_dipesan'])
        self.assertIsNone(pilihan['Pekarangan Dramaga']['alasan'])
        self.assertFalse(pilihan['Kebun Cibodas']['bisa_dipesan'])
        self.assertEqual(pilihan['Kebun Cibodas']['alasan'], 'Masih ada pesanan yang berjalan')
        self.assertFalse(pilihan['Sawah Ciampea']['bisa_dipesan'])

    def test_cuma_pemilik(self):
        self.client.force_authenticate(self.petugas)
        self.assertEqual(self.client.get(URL_PILIHAN).status_code, 403)


class DetailAksiTests(PemilikTestCase):
    def test_tombol_ikut_status(self):
        harapan = {
            Status.DIAJUKAN: (True, True, False),
            Status.DIKONFIRMASI: (False, True, True),
            Status.DIJADWALKAN: (False, True, True),
            Status.SAMPEL_DIAMBIL: (False, False, False),
            Status.SELESAI: (False, False, False),
        }
        for status, (ubah, batal, jadwal) in harapan.items():
            with self.subTest(status=status):
                PesananPemeriksaan.objects.all().delete()
                data = self.client.get(self.url(self.pesanan(status))).data
                self.assertEqual(
                    (data['bisa_ubah_usulan'], data['bisa_batal'], data['bisa_jadwal_ulang']),
                    (ubah, batal, jadwal),
                )


class UbahUsulanTests(PemilikTestCase):
    def test_ubah_selama_diajukan(self):
        pesanan = self.pesanan()
        response = self.client.patch(
            self.url(pesanan),
            {'tanggal_usulan': hari(6).isoformat(), 'sesi_usulan': 'siang', 'catatan': ' Lewat gang '},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        pesanan.refresh_from_db()
        self.assertEqual((pesanan.tanggal_usulan, pesanan.sesi_usulan), (hari(6), 'siang'))
        self.assertEqual(pesanan.catatan, 'Lewat gang')
        self.assertEqual(response.data['tanggal_usulan'], hari(6).isoformat())

    def test_udah_dikonfirmasi_ditolak(self):
        pesanan = self.pesanan(Status.DIKONFIRMASI)
        response = self.client.patch(
            self.url(pesanan), {'tanggal_usulan': hari(6).isoformat(), 'sesi_usulan': 'pagi'}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('Diajukan', response.data['non_field_errors'][0])

    def test_tanggal_lewat_ditolak_di_kolomnya(self):
        pesanan = self.pesanan()
        response = self.client.patch(
            self.url(pesanan), {'tanggal_usulan': hari(0).isoformat(), 'sesi_usulan': 'pagi'}, format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('tanggal_usulan', response.data)


class BatalkanTests(PemilikTestCase):
    def test_batal_masuk_riwayat(self):
        pesanan = self.pesanan(Status.DIJADWALKAN)

        response = self.client.post(self.url(pesanan, 'batalkan/'), {'alasan': 'Lahan lagi panen'}, format='json')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['status'], 'dibatalkan')
        riwayat = RiwayatPesanan.objects.filter(pesanan=pesanan).latest('id')
        self.assertEqual((riwayat.status_sesudah, riwayat.catatan), ('dibatalkan', 'Lahan lagi panen'))
        self.assertEqual(riwayat.oleh, self.pemilik)

    def test_alasan_wajib(self):
        pesanan = self.pesanan()
        response = self.client.post(self.url(pesanan, 'batalkan/'), {'alasan': '  '}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data['alasan'], ['Alasan pembatalan wajib diisi.'])

    def test_udah_diambil_sampelnya_nggak_bisa_batal(self):
        pesanan = self.pesanan(Status.SAMPEL_DIAMBIL)
        response = self.client.post(self.url(pesanan, 'batalkan/'), {'alasan': 'Berubah pikiran'}, format='json')
        self.assertEqual(response.status_code, 400)
        pesanan.refresh_from_db()
        self.assertEqual(pesanan.status, Status.SAMPEL_DIAMBIL)

    def test_pesanan_orang_lain_404(self):
        punya_dewi = buat_pesanan(buat_lahan(buat_pemilik('dewi'), nama='Lahan Dewi'))
        response = self.client.post(self.url(punya_dewi, 'batalkan/'), {'alasan': 'Iseng'}, format='json')
        self.assertEqual(response.status_code, 404)


class JadwalUlangTests(PemilikTestCase):
    def test_jadwal_ulang_balik_ke_dikonfirmasi(self):
        pesanan = self.pesanan(Status.DIJADWALKAN)

        response = self.client.post(
            self.url(pesanan, 'jadwal-ulang/'),
            {'tanggal': hari(8).isoformat(), 'sesi': 'siang', 'alasan': 'Ada acara keluarga'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        pesanan.refresh_from_db()
        self.assertEqual(pesanan.status, Status.DIKONFIRMASI)
        self.assertEqual((pesanan.tanggal_usulan, pesanan.sesi_usulan), (hari(8), 'siang'))
        self.assertIsNone(pesanan.tanggal_final)
        self.assertEqual(pesanan.petugas, self.petugas)
        riwayat = RiwayatPesanan.objects.filter(pesanan=pesanan).latest('id')
        self.assertEqual(riwayat.jenis, RiwayatPesanan.Jenis.JADWAL_ULANG)

    def test_masih_diajukan_belum_bisa(self):
        pesanan = self.pesanan()
        response = self.client.post(
            self.url(pesanan, 'jadwal-ulang/'),
            {'tanggal': hari(8).isoformat(), 'sesi': 'siang', 'alasan': 'Ada acara'},
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn('non_field_errors', response.data)

    def test_isian_salah_ditolak_per_kolom(self):
        pesanan = self.pesanan(Status.DIKONFIRMASI)
        response = self.client.post(
            self.url(pesanan, 'jadwal-ulang/'),
            {'tanggal': hari(40).isoformat(), 'sesi': 'malam', 'alasan': ''},
            format='json',
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {'tanggal', 'sesi', 'alasan'})


class TugasTests(APITestCase):
    def setUp(self):
        self.petugas = buat_petugas()
        self.pemilik = buat_pemilik()
        self.client.force_authenticate(self.petugas)

    def tugas(self, nama, status=Status.DIJADWALKAN, petugas=None, hari_final: int | None = 5):
        data = {'status': status, 'petugas': petugas or self.petugas}
        if hari_final is not None:
            data.update(tanggal_final=hari(hari_final), sesi_final='pagi')
        return buat_pesanan(buat_lahan(self.pemilik, nama=nama), **data)

    def test_cuma_tugas_sendiri_urut_jadwal(self):
        jauh = self.tugas('Lahan Jauh', hari_final=9)
        dekat = self.tugas('Lahan Dekat', hari_final=2)
        tanpa = self.tugas('Lahan Baru', status=Status.DIKONFIRMASI, hari_final=None)
        self.tugas('Lahan Laras', petugas=buat_petugas('laras'))

        response = self.client.get(URL_TUGAS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual([t['id'] for t in response.data], [dekat.pk, jauh.pk, tanpa.pk])
        pertama = response.data[0]
        self.assertEqual(pertama['pemilik'], self.pemilik.display_name)
        self.assertEqual(pertama['lahan']['alamat'], 'Cianjur')
        self.assertEqual(pertama['langkah_berikut'], {'ke': 'sampel_diambil', 'label': 'Tandai sampel diambil'})

    def test_filter_status_kayak_web(self):
        self.tugas('Lahan A')
        self.tugas('Lahan B', status=Status.DIPROSES)
        self.assertEqual(len(self.client.get(URL_TUGAS, {'status': 'dikerjakan'}).data), 1)
        self.assertEqual(len(self.client.get(URL_TUGAS, {'status': 'ngawur'}).data), 2)

    def test_pemilik_nggak_boleh(self):
        self.client.force_authenticate(self.pemilik)
        self.assertEqual(self.client.get(URL_TUGAS).status_code, 403)

    def test_detail_tugas_orang_lain_404(self):
        punya_laras = self.tugas('Lahan Laras', petugas=buat_petugas('laras'))
        self.assertEqual(self.client.get(f'{URL_TUGAS}{punya_laras.pk}/').status_code, 404)

    def test_lanjut_dua_langkah_terus_berhenti(self):
        tugas = self.tugas('Lahan A')
        url = f'{URL_TUGAS}{tugas.pk}/lanjut/'

        r1 = self.client.post(url, {'ke': 'sampel_diambil'}, format='json')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.data['langkah_berikut']['ke'], 'diproses')
        self.assertEqual(r1.data['riwayat'][-1]['status_sesudah'], 'sampel_diambil')

        r2 = self.client.post(url, {'ke': 'diproses'}, format='json')
        self.assertEqual(r2.status_code, 200)
        self.assertIsNone(r2.data['langkah_berikut'])

        # Diproses ke Selesai lewat modul hasil, bukan dari sini
        self.assertEqual(self.client.post(url, {'ke': 'selesai'}, format='json').status_code, 409)

    def test_tap_dobel_nggak_lompat_langkah(self):
        tugas = self.tugas('Lahan A')
        url = f'{URL_TUGAS}{tugas.pk}/lanjut/'
        self.client.post(url, {'ke': 'sampel_diambil'}, format='json')

        response = self.client.post(url, {'ke': 'sampel_diambil'}, format='json')

        self.assertEqual(response.status_code, 409)
        tugas.refresh_from_db()
        self.assertEqual(tugas.status, Status.SAMPEL_DIAMBIL)
