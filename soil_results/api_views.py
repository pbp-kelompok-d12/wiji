from rest_framework.exceptions import PermissionDenied
from collections.abc import Mapping
from django.db.models.deletion import ProtectedError
from .permissions import boleh_mengelola_hasil
from lands.models import Lahan
from .forms import HasilMandiriForm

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