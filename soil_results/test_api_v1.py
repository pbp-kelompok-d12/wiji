from datetime import date

from django.contrib.auth import get_user_model
from django.urls import reverse
from rest_framework.test import APITestCase

from core.models import ContaminantType
from inspections.models import JenisPemeriksaan, PesananPemeriksaan
from lands.models import Lahan
from .models import (
    ContaminantFinding,
    HasilPemeriksaan,
    NutrientMeasurement,
)


class HasilAPITests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        User = get_user_model()

        cls.pemilik = User.objects.create_user(
            username="pemilik_api", role="owner",
        )
        cls.orang_lain = User.objects.create_user(
            username="lain_api", role="owner",
        )
        cls.petugas = User.objects.create_user(
            username="petugas_api", role="officer",
        )
        cls.petugas_lain = User.objects.create_user(
            username="petugas_lain_api", role="officer",
        )
        cls.admin = User.objects.create_user(
            username="admin_api", is_staff=True,
        )

        cls.lahan = Lahan.objects.create(
            owner=cls.pemilik, nama="Kebun API",
        )
        cls.lahan_lain = Lahan.objects.create(
            owner=cls.orang_lain, nama="Kebun orang lain",
        )

        cls.mandiri = HasilPemeriksaan.objects.create(
            lahan=cls.lahan,
            dibuat_oleh=cls.pemilik,
            tanggal_pemeriksaan=date(2026, 1, 1),
            asal="mandiri",
            status_hasil="final",
            ph="6.50",
        )
        cls.hasil_lain = HasilPemeriksaan.objects.create(
            lahan=cls.lahan_lain,
            tanggal_pemeriksaan=date(2026, 1, 1),
            asal="mandiri",
            status_hasil="final",
        )

        jenis = JenisPemeriksaan.objects.create(
            nama="Dasar API", slug="dasar-api", tingkat=1,
        )
        pesanan = PesananPemeriksaan.objects.create(
            lahan=cls.lahan,
            jenis=jenis,
            petugas=cls.petugas,
            status="diproses",
            tanggal_usulan=date(2026, 1, 1),
            sesi_usulan="pagi",
        )
        cls.draf = HasilPemeriksaan.objects.create(
            lahan=cls.lahan,
            dibuat_oleh=cls.petugas,
            pesanan=pesanan,
            tanggal_pemeriksaan=date(2026, 1, 2),
            asal="wiji",
            status_hasil="draf",
        )

        NutrientMeasurement.objects.create(
            hasil=cls.mandiri,
            nama_unsur="Nitrogen",
            nilai="1.25",
            satuan="%",
        )
        kontaminan = ContaminantType.objects.create(nama="Timbal API")
        ContaminantFinding.objects.create(
            hasil=cls.mandiri,
            kontaminan=kontaminan,
            status="tidak_terdeteksi",
            satuan="mg/kg",
            batas_deteksi="0.01",
        )

    def setUp(self):
        self.url_daftar = reverse("soil_results_api:daftar_hasil")

    def url_detail(self, hasil):
        return reverse(
            "soil_results_api:detail_hasil",
            args=[hasil.pk],
        )

    def test_tanpa_login_ditolak(self):
        # SessionAuthentication saat ini mengembalikan 403.
        for url in [self.url_daftar, self.url_detail(self.mandiri)]:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 403)

    def test_pemilik_hanya_melihat_hasil_final_miliknya(self):
        self.client.force_login(self.pemilik)

        response = self.client.get(self.url_daftar)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.json()],
            [self.mandiri.pk],
        )

    def test_detail_orang_lain_dan_draf_ditolak(self):
        self.client.force_login(self.pemilik)

        for hasil in [self.hasil_lain, self.draf]:
            with self.subTest(hasil=hasil.pk):
                response = self.client.get(self.url_detail(hasil))
                self.assertEqual(response.status_code, 404)

    def test_petugas_bisa_melihat_draf_tugasnya(self):
        self.client.force_login(self.petugas)

        response = self.client.get(self.url_daftar)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.json()],
            [self.draf.pk],
        )

        response = self.client.get(self.url_detail(self.draf))
        self.assertEqual(response.status_code, 200)

    def test_petugas_lain_tidak_bisa_melihat_draf(self):
        self.client.force_login(self.petugas_lain)

        response = self.client.get(self.url_daftar)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

        response = self.client.get(self.url_detail(self.draf))
        self.assertEqual(response.status_code, 404)

    def test_admin_bisa_melihat_semua_hasil(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url_daftar)
        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [item["id"] for item in response.json()],
            [self.mandiri.pk, self.hasil_lain.pk, self.draf.pk],
        )

        response = self.client.get(self.url_detail(self.draf))
        self.assertEqual(response.status_code, 200)

    def test_detail_memuat_pengukuran_dan_kontaminan(self):
        self.client.force_login(self.pemilik)

        response = self.client.get(self.url_detail(self.mandiri))
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertEqual(data["ph"], "6.50")
        self.assertEqual(
            data["nutrient_measurements"][0]["nama_unsur"],
            "Nitrogen",
        )
        self.assertEqual(
            data["contaminant_findings"][0]["kontaminan_nama"],
            "Timbal API",
        )
        self.assertIsNone(data["contaminant_findings"][0]["nilai"])
        self.assertFalse(data["ada_dokumen"])
        self.assertNotIn("dokumen_laboratorium", data)

    def test_filter_asal(self):
        self.client.force_login(self.admin)

        response = self.client.get(self.url_daftar, {"asal": "wiji"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.json()],
            [self.draf.pk],
        )

    def test_filter_lahan_dan_asal(self):
        self.client.force_login(self.admin)

        response = self.client.get(
            self.url_daftar,
            {"lahan": str(self.lahan.pk), "asal": "mandiri"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.json()],
            [self.mandiri.pk],
        )

    def test_filter_tidak_membuka_data_orang_lain(self):
        self.client.force_login(self.pemilik)

        response = self.client.get(
            self.url_daftar,
            {"lahan": str(self.lahan_lain.pk)},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [])

    def test_filter_invalid_ditolak(self):
        self.client.force_login(self.pemilik)

        for parameter in [
            {"lahan": "bukan-uuid"},
            {"asal": "asal-sembarang"},
        ]:
            with self.subTest(parameter=parameter):
                response = self.client.get(self.url_daftar, parameter)
                self.assertEqual(response.status_code, 400)

    def test_method_yang_belum_didukung_ditolak(self):
        self.client.force_login(self.pemilik)

        kasus = [
            (self.url_daftar, ["put", "patch", "delete"]),
            (
                self.url_detail(self.mandiri),
                ["post", "put", "patch", "delete"],
            ),
        ]

        for url, methods in kasus:
            for method in methods:
                with self.subTest(url=url, method=method):
                    response = getattr(self.client, method)(
                        url, {}, format="json",
                    )
                    self.assertEqual(response.status_code, 405)

    def data_hasil_baru(self, **perubahan):
        data = {
            "lahan": str(self.lahan.pk),
            "sumber": "Laboratorium pengujian",
            "tanggal_pemeriksaan": "2026-01-01",
            "ph": "6.50",
            "kelembapan": "40.00",
            "bahan_organik": "2.50",
            "tekstur": "Lempung",
            "catatan": "Data percobaan API",
        }
        data.update(perubahan)
        return data

    def test_pemilik_bisa_tambah_hasil_dengan_token(self):
        from rest_framework.authtoken.models import Token

        token = Token.objects.create(user=self.pemilik)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {token.key}",
        )
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            HasilPemeriksaan.objects.count(),
            jumlah_awal + 1,
        )

        hasil = HasilPemeriksaan.objects.get(pk=response.data["id"])
        self.assertEqual(hasil.lahan_id, self.lahan.pk)
        self.assertEqual(hasil.dibuat_oleh_id, self.pemilik.pk)
        self.assertEqual(hasil.asal, "mandiri")
        self.assertEqual(hasil.status_hasil, "final")
        self.assertEqual(response.data["ph"], "6.50")

    def test_identitas_dan_status_tidak_bisa_dipalsukan(self):
        self.client.force_login(self.pemilik)

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(
                dibuat_oleh=self.orang_lain.pk,
                asal="wiji",
                status_hasil="draf",
                pesanan=self.draf.pesanan_id,
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        hasil = HasilPemeriksaan.objects.get(pk=response.data["id"])

        self.assertEqual(hasil.dibuat_oleh_id, self.pemilik.pk)
        self.assertEqual(hasil.asal, "mandiri")
        self.assertEqual(hasil.status_hasil, "final")
        self.assertIsNone(hasil.pesanan_id)

    def test_tambah_tanpa_login_ditolak(self):
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_petugas_tidak_bisa_tambah_hasil_mandiri(self):
        self.client.force_login(self.petugas)
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_tambah_di_lahan_orang_lain_ditolak(self):
        self.client.force_login(self.pemilik)
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(lahan=str(self.lahan_lain.pk)),
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_tambah_di_lahan_arsip_ditolak(self):
        self.client.force_login(self.pemilik)
        self.lahan.diarsipkan = True
        self.lahan.save(update_fields=["diarsipkan"])
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_input_tambah_invalid_ditolak(self):
        from datetime import timedelta
        from django.utils import timezone

        self.client.force_login(self.pemilik)
        jumlah_awal = HasilPemeriksaan.objects.count()
        besok = (timezone.localdate() + timedelta(days=1)).isoformat()

        kasus = [
            ("lahan", "bukan-uuid"),
            ("sumber", ""),
            ("tanggal_pemeriksaan", besok),
            ("ph", "15"),
            ("ph", "-1"),
            ("kelembapan", "101"),
            ("bahan_organik", "-1"),
        ]

        for field, nilai in kasus:
            with self.subTest(field=field, nilai=nilai):
                response = self.client.post(
                    self.url_daftar,
                    self.data_hasil_baru(**{field: nilai}),
                    format="json",
                )

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
                self.assertEqual(
                    HasilPemeriksaan.objects.count(), jumlah_awal,
                )

    def test_lahan_wajib_diisi(self):
        self.client.force_login(self.pemilik)
        data = self.data_hasil_baru()
        del data["lahan"]
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar, data, format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("lahan", response.data)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_pilihan_lahan_hanya_milik_sendiri_dan_aktif(self):
        self.client.force_login(self.pemilik)

        Lahan.objects.create(
            owner=self.pemilik,
            nama="Lahan arsip",
            diarsipkan=True,
        )
        lahan_baru = Lahan.objects.create(
            owner=self.pemilik,
            nama="Lahan tanpa hasil",
        )

        response = self.client.get(
            reverse("soil_results_api:pilihan_lahan"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertCountEqual(
            [item["id"] for item in response.json()],
            [str(self.lahan.pk), str(lahan_baru.pk)],
        )

    def test_pilihan_lahan_menolak_tamu_dan_petugas(self):
        url = reverse("soil_results_api:pilihan_lahan")

        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

        self.client.force_login(self.petugas)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 403)

    def data_hasil_baru(self, **perubahan):
        data = {
            "lahan": str(self.lahan.pk),
            "sumber": "Laboratorium pengujian",
            "tanggal_pemeriksaan": "2026-01-01",
            "ph": "6.50",
            "kelembapan": "40.00",
            "bahan_organik": "2.50",
            "tekstur": "Lempung",
            "catatan": "Data percobaan API",
        }
        data.update(perubahan)
        return data

    def test_pemilik_bisa_tambah_hasil_dengan_token(self):
        from rest_framework.authtoken.models import Token

        token = Token.objects.create(user=self.pemilik)
        self.client.credentials(
            HTTP_AUTHORIZATION=f"Token {token.key}",
        )
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            HasilPemeriksaan.objects.count(),
            jumlah_awal + 1,
        )

        hasil = HasilPemeriksaan.objects.get(pk=response.data["id"])
        self.assertEqual(hasil.lahan_id, self.lahan.pk)
        self.assertEqual(hasil.dibuat_oleh_id, self.pemilik.pk)
        self.assertEqual(hasil.asal, "mandiri")
        self.assertEqual(hasil.status_hasil, "final")
        self.assertEqual(response.data["ph"], "6.50")

    def test_identitas_dan_status_tidak_bisa_dipalsukan(self):
        self.client.force_login(self.pemilik)

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(
                dibuat_oleh=self.orang_lain.pk,
                asal="wiji",
                status_hasil="draf",
                pesanan=self.draf.pesanan_id,
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)
        hasil = HasilPemeriksaan.objects.get(pk=response.data["id"])

        self.assertEqual(hasil.dibuat_oleh_id, self.pemilik.pk)
        self.assertEqual(hasil.asal, "mandiri")
        self.assertEqual(hasil.status_hasil, "final")
        self.assertIsNone(hasil.pesanan_id)

    def test_tambah_tanpa_login_ditolak(self):
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_petugas_tidak_bisa_tambah_hasil_mandiri(self):
        self.client.force_login(self.petugas)
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_tambah_di_lahan_orang_lain_ditolak(self):
        self.client.force_login(self.pemilik)
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(lahan=str(self.lahan_lain.pk)),
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_tambah_di_lahan_arsip_ditolak(self):
        self.client.force_login(self.pemilik)
        self.lahan.diarsipkan = True
        self.lahan.save(update_fields=["diarsipkan"])
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar,
            self.data_hasil_baru(),
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )

    def test_input_tambah_invalid_ditolak(self):
        from datetime import timedelta
        from django.utils import timezone

        self.client.force_login(self.pemilik)
        jumlah_awal = HasilPemeriksaan.objects.count()
        besok = (timezone.localdate() + timedelta(days=1)).isoformat()

        kasus = [
            ("lahan", "bukan-uuid"),
            ("sumber", ""),
            ("tanggal_pemeriksaan", besok),
            ("ph", "15"),
            ("ph", "-1"),
            ("kelembapan", "101"),
            ("bahan_organik", "-1"),
        ]

        for field, nilai in kasus:
            with self.subTest(field=field, nilai=nilai):
                response = self.client.post(
                    self.url_daftar,
                    self.data_hasil_baru(**{field: nilai}),
                    format="json",
                )

                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
                self.assertEqual(
                    HasilPemeriksaan.objects.count(), jumlah_awal,
                )

    def test_lahan_wajib_diisi(self):
        self.client.force_login(self.pemilik)
        data = self.data_hasil_baru()
        del data["lahan"]
        jumlah_awal = HasilPemeriksaan.objects.count()

        response = self.client.post(
            self.url_daftar, data, format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("lahan", response.data)
        self.assertEqual(
            HasilPemeriksaan.objects.count(), jumlah_awal,
        )