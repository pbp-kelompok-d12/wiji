from rest_framework.exceptions import PermissionDenied
from collections.abc import Mapping
from django.db.models.deletion import ProtectedError
from .permissions import boleh_mengelola_hasil
from lands.models import Lahan
from .forms import (
    ContaminantFindingForm,
    HasilMandiriForm,
    HasilPetugasForm,
    NutrientMeasurementForm,
)
from .models import HasilPemeriksaan, NutrientMeasurement, ContaminantFinding
from .permissions import boleh_mengelola_hasil, pastikan_boleh_mengelola
from django.db import IntegrityError, transaction
from core.models import ContaminantType
from django.core.exceptions import ValidationError as DjangoValidationError
from inspections.models import PesananPemeriksaan
from .services import finalkan_hasil_petugas

from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.response import Response

from accounts.permissions import (
    API_AUTH,
    IsAdminWiji,
    IsPemilik,
    IsPetugas,
)
from .models import HasilPemeriksaan
from .serializers import (
    DetailHasilPemeriksaanSerializer,
    HasilPemeriksaanSerializer,
    NutrientMeasurementSerializer,
    ContaminantFindingSerializer,
)
from .views import hasil_yang_bisa_dibaca

class LahanHasilInputSerializer(serializers.Serializer):
    lahan = serializers.UUIDField(
        error_messages={
            "required": "Pilih lahan terlebih dahulu.",
            "invalid": "ID lahan tidak valid.",
            "null": "Pilih lahan terlebih dahulu.",
        },
    )

class FilterHasilSerializer(serializers.Serializer):
    lahan = serializers.UUIDField(required=False)
    asal = serializers.ChoiceField(
        choices=HasilPemeriksaan.Asal.choices,
        required=False,
    )


@api_view(["GET", "POST"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik | IsPetugas | IsAdminWiji])
def daftar_hasil(request):
    if request.method == "POST":
        if not request.user.is_owner:
            raise PermissionDenied(
                "Hanya pemilik lahan yang dapat memasukkan hasil mandiri."
            )

        input_lahan = LahanHasilInputSerializer(data=request.data)
        input_lahan.is_valid(raise_exception=True)

        lahan = get_object_or_404(
            Lahan,
            pk=input_lahan.validated_data["lahan"],
            owner=request.user,
            diarsipkan=False,
        )

        # Pakai validasi form web: sumber wajib, rentang nilai,
        # dan tanggal pemeriksaan tidak boleh di masa depan.
        form = HasilMandiriForm(data=request.data)

        if not form.is_valid():
            errors = {
                (
                    "non_field_errors"
                    if field == "__all__"
                    else field
                ): [str(pesan) for pesan in pesan_list]
                for field, pesan_list in form.errors.items()
            }
            raise serializers.ValidationError(errors)

        hasil = form.save(commit=False)

        # Identitas dan status ditentukan server, bukan input pengguna.
        hasil.lahan = lahan
        hasil.dibuat_oleh = request.user
        hasil.asal = HasilPemeriksaan.Asal.MANDIRI
        hasil.status_hasil = HasilPemeriksaan.StatusHasil.FINAL
        hasil.save()

        return Response(
            DetailHasilPemeriksaanSerializer(hasil, context={"request": request},).data,
            status=201,
        )

    filter_form = FilterHasilSerializer(data=request.query_params)
    filter_form.is_valid(raise_exception=True)

    hasil_list = hasil_yang_bisa_dibaca(request.user)

    lahan_id = filter_form.validated_data.get("lahan")
    asal = filter_form.validated_data.get("asal")

    if lahan_id is not None:
        hasil_list = hasil_list.filter(lahan_id=lahan_id)

    if asal is not None:
        hasil_list = hasil_list.filter(asal=asal)

    serializer = HasilPemeriksaanSerializer(
        hasil_list,
        many=True,
    )
    return Response(serializer.data)


@api_view(["GET", "PATCH", "DELETE"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik | IsPetugas | IsAdminWiji])
def detail_hasil(request, hasil_id):
    if request.method == "GET":
        queryset = hasil_yang_bisa_dibaca(request.user).prefetch_related(
            "nutrient_measurements",
            "contaminant_findings__kontaminan",
        )
        hasil = get_object_or_404(queryset, pk=hasil_id)
        return Response(
            DetailHasilPemeriksaanSerializer(
                hasil, context={"request": request},
            ).data,
        )

    if not request.user.is_owner:
        raise PermissionDenied(
            "Hanya pemilik lahan yang dapat mengubah atau menghapus hasil mandiri."
        )

    hasil = get_object_or_404(
        HasilPemeriksaan.objects.select_related("lahan"),
        pk=hasil_id,
        lahan__owner=request.user,
        lahan__diarsipkan=False,
        asal=HasilPemeriksaan.Asal.MANDIRI,
    )

    if not boleh_mengelola_hasil(request.user, hasil):
        return Response(
            {"detail": "Hasil sudah digunakan dalam rencana pengelolaan."},
            status=409,
        )

    if request.method == "DELETE":
        try:
            hasil.delete()
        except ProtectedError:
            return Response(
                {"detail": "Hasil masih digunakan dalam rekomendasi atau data terkait."},
                status=409,
            )
        return Response(status=204)

    if not isinstance(request.data, Mapping):
        raise serializers.ValidationError(
            {"detail": "Kirim data hasil dalam bentuk objek JSON."}
        )

    # PATCH mengisi field yang absen dengan nilai saat ini.
    # Field yang boleh berubah mengikuti daftar field form web.
    form_awal = HasilMandiriForm(instance=hasil)
    data = {
        field: request.data.get(field, form_awal.initial.get(field))
        for field in form_awal.fields
    }
    form = HasilMandiriForm(data=data, instance=hasil)

    if not form.is_valid():
        errors = {
            ("non_field_errors" if field == "__all__" else field): list(pesan)
            for field, pesan in form.errors.items()
        }
        raise serializers.ValidationError(errors)

    hasil = form.save()
    return Response(
        DetailHasilPemeriksaanSerializer(
            hasil, context={"request": request},
        ).data,
    )


@api_view(["GET"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def pilihan_lahan(request):
    lahan_list = Lahan.objects.filter(
        owner=request.user,
        diarsipkan=False,
    ).order_by("nama", "pk")

    return Response([
        {
            "id": str(lahan.pk),
            "nama": lahan.nama or "Lahan tanpa nama",
        }
        for lahan in lahan_list
    ])

def _validasi_form_pengukuran(form):
    if not form.is_valid():
        raise serializers.ValidationError({
            "non_field_errors" if field == "__all__" else field: list(pesan)
            for field, pesan in form.errors.items()
        })


@api_view(["POST"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik | IsPetugas])
def tambah_unsur_hara(request, hasil_id):
    hasil = get_object_or_404(
        hasil_yang_bisa_dibaca(request.user),
        pk=hasil_id,
    )
    pastikan_boleh_mengelola(request.user, hasil)

    if not isinstance(request.data, Mapping):
        raise serializers.ValidationError(
            {"detail": "Kirim data pengukuran dalam bentuk objek JSON."}
        )

    form = NutrientMeasurementForm(data=request.data)
    _validasi_form_pengukuran(form)

    pengukuran = form.save(commit=False)
    pengukuran.hasil = hasil
    pengukuran.save()

    return Response(NutrientMeasurementSerializer(pengukuran).data, status=201)


@api_view(["PATCH", "DELETE"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik | IsPetugas])
def kelola_unsur_hara(request, pengukuran_id):
    pengukuran = get_object_or_404(
        NutrientMeasurement.objects.select_related(
            "hasil__lahan", "hasil__pesanan",
        ),
        pk=pengukuran_id,
        hasil__in=hasil_yang_bisa_dibaca(request.user),
    )
    pastikan_boleh_mengelola(request.user, pengukuran.hasil)

    if request.method == "DELETE":
        pengukuran.delete()
        return Response(status=204)

    if not isinstance(request.data, Mapping):
        raise serializers.ValidationError(
            {"detail": "Kirim data pengukuran dalam bentuk objek JSON."}
        )

    form_awal = NutrientMeasurementForm(instance=pengukuran)
    data = {
        field: request.data.get(field, form_awal.initial.get(field))
        for field in form_awal.fields
    }
    form = NutrientMeasurementForm(data=data, instance=pengukuran)
    _validasi_form_pengukuran(form)

    return Response(NutrientMeasurementSerializer(form.save()).data)

@api_view(["GET"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik | IsPetugas])
def jenis_kontaminan(request):
    pilihan = ContaminantType.objects.order_by("nama", "pk").values("id", "nama")
    return Response(list(pilihan))


def _simpan_temuan_kontaminan(form):
    _validasi_form_pengukuran(form)

    try:
        with transaction.atomic():
            return form.save()
    except IntegrityError:
        # Form sudah mengecek duplikat. Constraint database menangani
        # dua permintaan yang mencoba menyimpan jenis yang sama bersamaan.
        temuan = form.instance
        duplikat = ContaminantFinding.objects.filter(
            hasil_id=temuan.hasil_id,
            kontaminan_id=temuan.kontaminan_id,
        ).exclude(pk=temuan.pk)
        if duplikat.exists():
            raise serializers.ValidationError({
                "kontaminan": ["Kontaminan ini sudah dicatat pada hasil tersebut."]
            })
        raise


@api_view(["POST"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik | IsPetugas])
def tambah_kontaminan(request, hasil_id):
    hasil = get_object_or_404(
        hasil_yang_bisa_dibaca(request.user),
        pk=hasil_id,
    )
    pastikan_boleh_mengelola(request.user, hasil)

    if not isinstance(request.data, Mapping):
        raise serializers.ValidationError(
            {"detail": "Kirim temuan dalam bentuk objek JSON."}
        )

    form = ContaminantFindingForm(data=request.data, hasil=hasil)
    temuan = _simpan_temuan_kontaminan(form)
    return Response(ContaminantFindingSerializer(temuan).data, status=201)


@api_view(["PATCH", "DELETE"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik | IsPetugas])
def kelola_kontaminan(request, temuan_id):
    temuan = get_object_or_404(
        ContaminantFinding.objects.select_related(
            "hasil__lahan", "hasil__pesanan", "kontaminan",
        ),
        pk=temuan_id,
        hasil__in=hasil_yang_bisa_dibaca(request.user),
    )
    pastikan_boleh_mengelola(request.user, temuan.hasil)

    if request.method == "DELETE":
        temuan.delete()
        return Response(status=204)

    if not isinstance(request.data, Mapping):
        raise serializers.ValidationError(
            {"detail": "Kirim temuan dalam bentuk objek JSON."}
        )

    form_awal = ContaminantFindingForm(hasil=temuan.hasil, instance=temuan)
    data = {
        field: request.data.get(field, form_awal.initial.get(field))
        for field in form_awal.fields
    }
    form = ContaminantFindingForm(
        data=data,
        hasil=temuan.hasil,
        instance=temuan,
    )
    temuan = _simpan_temuan_kontaminan(form)
    return Response(ContaminantFindingSerializer(temuan).data)

@api_view(["GET","POST"])
@authentication_classes(API_AUTH)
@permission_classes([IsPetugas])
@transaction.atomic
def simpan_draf_petugas(request, pesanan_id):
    if request.method == "POST" and not isinstance(request.data, Mapping):
        raise serializers.ValidationError(
            {"detail": "Kirim data draf dalam bentuk objek JSON."}
        )

    # Urutan kunci sama dengan finalisasi: pesanan dahulu, lalu hasil.
    pesanan = get_object_or_404(
        PesananPemeriksaan.objects.select_for_update(),
        pk=pesanan_id,
        petugas=request.user,
    )

    if pesanan.status != PesananPemeriksaan.Status.DIPROSES:
        return Response(
            {"detail": "Draf hanya bisa disimpan saat pesanan Diproses."},
            status=409,
        )

    if pesanan.lahan.diarsipkan:
        raise PermissionDenied("Hasil pada lahan arsip tidak dapat diisi.")

    hasil = HasilPemeriksaan.objects.select_for_update().filter(
        pesanan=pesanan,
    ).first()
    baru = hasil is None

    if request.method == "GET":
        if baru:
            return Response(status=204)

        if hasil.asal != HasilPemeriksaan.Asal.WIJI:
            raise PermissionDenied("Hasil ini tidak dapat dibuka sebagai draf Wiji.")

        hasil.pesanan = pesanan
        pastikan_boleh_mengelola(request.user, hasil)
        return Response(
            DetailHasilPemeriksaanSerializer(
                hasil, context={"request": request},
            ).data,
        )

    if baru:
        hasil = HasilPemeriksaan(
            pesanan=pesanan,
            lahan=pesanan.lahan,
            dibuat_oleh=request.user,
            asal=HasilPemeriksaan.Asal.WIJI,
            status_hasil=HasilPemeriksaan.StatusHasil.DRAF,
            sumber="Pemeriksaan Wiji",
        )
    else:
        hasil.pesanan = pesanan
        if hasil.asal != HasilPemeriksaan.Asal.WIJI:
            raise PermissionDenied("Hasil ini tidak dapat diubah sebagai draf Wiji.")
        pastikan_boleh_mengelola(request.user, hasil)

    form_awal = HasilPetugasForm(instance=hasil)
    data = {
        field: request.data.get(field, form_awal.initial.get(field))
        for field in form_awal.fields
    }
    form = HasilPetugasForm(data=data, instance=hasil)
    _validasi_form_pengukuran(form)

    hasil = form.save()
    return Response(
        DetailHasilPemeriksaanSerializer(
            hasil, context={"request": request},
        ).data,
        status=201 if baru else 200,
    )


@api_view(["POST"])
@authentication_classes(API_AUTH)
@permission_classes([IsPetugas])
def finalisasi_hasil(request, hasil_id):
    try:
        hasil = finalkan_hasil_petugas(
            hasil_id=hasil_id,
            user=request.user,
        )
    except DjangoValidationError as error:
        raise serializers.ValidationError(
            {"non_field_errors": error.messages}
        ) from error

    return Response(
        DetailHasilPemeriksaanSerializer(
            hasil, context={"request": request},
        ).data,
    )