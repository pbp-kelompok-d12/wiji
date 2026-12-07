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
                ["post", "put"],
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

    def test_patch_mandiri_mempertahankan_field_yang_tidak_dikirim(self):
        self.client.force_login(self.pemilik)

        response = self.client.patch(
            self.url_detail(self.mandiri),
            {
                "sumber": "Lab uji",
                "ph": "7.25",
                "lahan": str(self.lahan_lain.pk),
                "asal": "wiji",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.mandiri.refresh_from_db()
        self.assertEqual(response.data["ph"], "7.25")
        self.assertEqual(self.mandiri.tanggal_pemeriksaan, date(2026, 1, 1))
        self.assertEqual(self.mandiri.lahan_id, self.lahan.pk)
        self.assertEqual(self.mandiri.asal, "mandiri")
        self.assertTrue(response.data["boleh_ubah_mandiri"])

    def test_ubah_dan_hapus_hasil_orang_lain_ditolak(self):
        self.client.force_login(self.pemilik)
        url = self.url_detail(self.hasil_lain)

        response = self.client.patch(url, {"ph": "7"}, format="json")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertTrue(
            HasilPemeriksaan.objects.filter(pk=self.hasil_lain.pk).exists()
        )

    def test_pemilik_bisa_hapus_hasil_mandiri(self):
        self.client.force_login(self.pemilik)

        response = self.client.delete(self.url_detail(self.mandiri))

        self.assertEqual(response.status_code, 204)
        self.assertFalse(
            HasilPemeriksaan.objects.filter(pk=self.mandiri.pk).exists()
        )

    def test_pemilik_bisa_tambah_ubah_dan_hapus_pengukuran(self):
        self.client.force_login(self.pemilik)
        url_tambah = reverse(
            "soil_results_api:tambah_unsur_hara",
            args=[self.mandiri.pk],
        )
        response = self.client.post(
            url_tambah,
            {"nama_unsur": "Fosfor", "nilai": "12.5", "satuan": "mg/kg"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        pengukuran_id = response.data["id"]
        url_kelola = reverse(
            "soil_results_api:kelola_unsur_hara",
            args=[pengukuran_id],
        )

        response = self.client.patch(
            url_kelola, {"nilai": "14"}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["nama_unsur"], "Fosfor")
        self.assertEqual(response.data["satuan"], "mg/kg")
        self.assertEqual(response.data["nilai"], "14.0000")

        self.assertEqual(self.client.delete(url_kelola).status_code, 204)
        self.assertFalse(
            self.mandiri.nutrient_measurements.filter(pk=pengukuran_id).exists()
        )

    def test_pengukuran_milik_orang_lain_ditolak(self):
        self.client.force_login(self.orang_lain)
        pengukuran = self.mandiri.nutrient_measurements.get()
        url = reverse(
            "soil_results_api:kelola_unsur_hara",
            args=[pengukuran.pk],
        )

        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertTrue(
            self.mandiri.nutrient_measurements.filter(pk=pengukuran.pk).exists()
        )

    def test_petugas_hanya_bisa_menambah_pengukuran_selama_draf(self):
        self.client.force_login(self.petugas)
        url = reverse(
            "soil_results_api:tambah_unsur_hara",
            args=[self.draf.pk],
        )
        data = {"nama_unsur": "Kalium", "nilai": "0.32", "satuan": "cmol(+)/kg"}

        respons = self.client.post(url, {**data, "nilai": "-1"}, format="json")
        self.assertEqual(respons.status_code, 400)
        self.assertIn("nilai", respons.data)

        respons = self.client.post(url, data, format="json")
        self.assertEqual(respons.status_code, 201, respons.data)

        self.draf.status_hasil = "final"
        self.draf.save(update_fields=["status_hasil"])

        respons = self.client.post(url, data, format="json")
        self.assertEqual(respons.status_code, 403)
        self.assertEqual(self.draf.nutrient_measurements.count(), 1)

    def test_pilihan_jenis_kontaminan_memakai_referensi(self):
        self.client.force_login(self.pemilik)
        jenis = self.mandiri.contaminant_findings.get().kontaminan

        response = self.client.get(reverse("soil_results_api:jenis_kontaminan"))

        self.assertEqual(response.status_code, 200)
        self.assertIn({"id": jenis.pk, "nama": jenis.nama}, response.data)

    def test_pemilik_bisa_tambah_ubah_dan_hapus_temuan(self):
        self.client.force_login(self.pemilik)
        jenis = ContaminantType.objects.create(nama="Kadmium API")
        url_tambah = reverse(
            "soil_results_api:tambah_kontaminan", args=[self.mandiri.pk],
        )

        response = self.client.post(
            url_tambah,
            {
                "kontaminan": jenis.pk,
                "status": "terdeteksi",
                "nilai": "0.25",
                "satuan": "mg/kg",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        temuan_id = response.data["id"]
        url_kelola = reverse(
            "soil_results_api:kelola_kontaminan", args=[temuan_id],
        )

        response = self.client.patch(
            url_kelola, {"status": "tidak_terdeteksi"}, format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("nilai", response.data)

        response = self.client.patch(
            url_kelola,
            {"status": "tidak_terdeteksi", "nilai": None},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data["nilai"])
        self.assertEqual(response.data["kontaminan"], jenis.pk)

        self.assertEqual(self.client.delete(url_kelola).status_code, 204)
        self.assertFalse(ContaminantFinding.objects.filter(pk=temuan_id).exists())

    def test_jenis_kontaminan_duplikat_ditolak(self):
        self.client.force_login(self.pemilik)
        temuan = self.mandiri.contaminant_findings.get()
        url = reverse(
            "soil_results_api:tambah_kontaminan", args=[self.mandiri.pk],
        )

        response = self.client.post(
            url,
            {"kontaminan": temuan.kontaminan_id, "status": "tidak_terdeteksi"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("kontaminan", response.data)
        self.assertEqual(self.mandiri.contaminant_findings.count(), 1)

    def test_temuan_milik_orang_lain_tidak_bisa_dihapus(self):
        self.client.force_login(self.orang_lain)
        temuan = self.mandiri.contaminant_findings.get()
        url = reverse("soil_results_api:kelola_kontaminan", args=[temuan.pk])

        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertTrue(ContaminantFinding.objects.filter(pk=temuan.pk).exists())

    def test_petugas_bisa_buat_dan_lanjutkan_draf(self):
        self.client.force_login(self.petugas)
        pesanan_id = self.draf.pesanan_id
        self.draf.delete()
        url = reverse("soil_results_api:simpan_draf_petugas", args=[pesanan_id])
        self.assertEqual(self.client.get(url).status_code, 204)

        response = self.client.post(
            url,
            {"tanggal_pemeriksaan": "2026-01-02", "ph": "6.50"},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        hasil_id = response.data["id"]
        self.assertEqual(response.data["status_hasil"], "draf")
        self.assertTrue(response.data["boleh_kelola_draf"])

        response = self.client.post(url, {"tekstur": "Lempung"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["id"], hasil_id)
        self.assertEqual(response.data["ph"], "6.50")
        self.assertEqual(response.data["tekstur"], "Lempung")

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["id"], hasil_id)
        self.assertEqual(response.data["tekstur"], "Lempung")

        self.client.force_login(self.pemilik)
        hasil = HasilPemeriksaan.objects.get(pk=hasil_id)
        self.assertEqual(self.client.get(self.url_detail(hasil)).status_code, 404)

    def test_petugas_lain_tidak_bisa_mengisi_atau_finalisasi(self):
        self.client.force_login(self.petugas_lain)
        url_draf = reverse(
            "soil_results_api:simpan_draf_petugas", args=[self.draf.pesanan_id],
        )
        url_final = reverse("soil_results_api:finalisasi_hasil", args=[self.draf.pk])

        self.assertEqual(self.client.post(url_draf, {}, format="json").status_code, 404)
        self.assertEqual(self.client.post(url_final, {}, format="json").status_code, 404)

    def test_finalisasi_memeriksa_data_dan_menyelesaikan_pesanan(self):
        self.client.force_login(self.petugas)
        url = reverse("soil_results_api:finalisasi_hasil", args=[self.draf.pk])
        pesanan = self.draf.pesanan

        response = self.client.post(url, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.draf.refresh_from_db()
        pesanan.refresh_from_db()
        self.assertEqual(self.draf.status_hasil, "draf")
        self.assertEqual(pesanan.status, "diproses")

        self.draf.ph = "6.50"
        self.draf.kelembapan = "30"
        self.draf.bahan_organik = "2"
        self.draf.tekstur = "Lempung"
        self.draf.save()

        response = self.client.post(url, {}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status_hasil"], "final")
        self.assertFalse(response.data["boleh_kelola_draf"])
        pesanan.refresh_from_db()
        self.assertEqual(pesanan.status, "selesai")
        self.assertTrue(pesanan.riwayat.filter(status_sesudah="selesai").exists())

        self.client.force_login(self.pemilik)
        self.assertEqual(self.client.get(self.url_detail(self.draf)).status_code, 200)
    