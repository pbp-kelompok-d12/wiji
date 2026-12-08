from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.views.decorators.cache import never_cache
from rest_framework import status
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
)
from rest_framework.response import Response

from accounts.permissions import API_AUTH, IsPemilik
from lands.models import Lahan, ManagementGoal
from soil_results.models import HasilPemeriksaan

from .models import ManagementPlan, RecommendationSnapshot
from .serializers import (
    ManagementPlanCreateSerializer,
    ManagementPlanDetailSerializer,
    ManagementPlanFilterSerializer,
    ManagementPlanListResponseSerializer,
    ManagementPlanUpdateSerializer,
    RecommendationQuerySerializer,
    RecommendationResponseSerializer,
)
from .services import RecommendationInputError, calculate_recommendations


def _invalid(message, details=None):
    payload = {"error": message}
    if details is not None:
        payload["details"] = details
    return Response(payload, status=status.HTTP_400_BAD_REQUEST)


def _not_found(message):
    return Response(
        {"error": message},
        status=status.HTTP_404_NOT_FOUND,
    )


def _buat_rencana(request):
    input_rencana = ManagementPlanCreateSerializer(data=request.data)
    if not input_rencana.is_valid():
        return _invalid("Data rencana tidak valid.", input_rencana.errors)

    nilai = input_rencana.validated_data
    lahan = Lahan.objects.filter(
        pk=nilai["lahan"],
        owner=request.user,
        diarsipkan=False,
    ).first()
    if lahan is None:
        return _not_found("Lahan tidak ditemukan atau tidak dapat digunakan.")
    area = nilai.get("luas_tanam_m2")
    if (
        area is not None
        and lahan.luas_m2 is not None
        and area > lahan.luas_m2
    ):
        return _invalid(
            "Luas tanam melebihi luas lahan.",
            {"luas_tanam_m2": ["Luas tanam tidak boleh melebihi luas lahan."]},
        )

    hasil = HasilPemeriksaan.objects.filter(
        pk=nilai["hasil"],
        status_hasil=HasilPemeriksaan.StatusHasil.FINAL,
    ).select_related("lahan").first()
    if hasil is None:
        return _not_found("Hasil pemeriksaan final tidak ditemukan.")
    if hasil.lahan_id != lahan.pk:
        return _invalid(
            "Hasil pemeriksaan tidak sesuai dengan lahan yang dipilih."
        )

    tujuan = ManagementGoal.objects.filter(pk=nilai["tujuan"]).first()
    if tujuan is None:
        return _not_found("Tujuan pengelolaan tidak ditemukan.")
    if not tujuan.aktif:
        return _invalid("Tujuan pengelolaan sudah tidak aktif.")

    try:
        hasil_scoring = calculate_recommendations(
            lahan=lahan,
            hasil_pemeriksaan=hasil,
            tujuan=tujuan,
        )
    except RecommendationInputError as exc:
        return _invalid(str(exc))

    if hasil_scoring.get("risiko_tinggi"):
        return Response(
            {
                "error": (
                    "Pembuatan rencana dihentikan karena hasil pemeriksaan "
                    "memerlukan penilaian ahli."
                ),
                "risiko_tinggi": True,
                "temuan_risiko": hasil_scoring["temuan_risiko"],
                "hasil_id": hasil.pk,
            },
            status=status.HTTP_409_CONFLICT,
        )

    kandidat = next(
        (
            item
            for item in hasil_scoring["rekomendasi"]
            if item.tanaman.pk == nilai["tanaman"]
        ),
        None,
    )
    if kandidat is None:
        return _invalid(
            "Tanaman tersebut bukan rekomendasi aman untuk input saat ini."
        )

    data_rencana = {
        key: nilai[key]
        for key in (
            "luas_tanam_m2",
            "jumlah_bibit",
            "tanggal_tanam",
            "catatan",
        )
        if key in nilai
    }

    try:
        with transaction.atomic():
            snapshot = RecommendationSnapshot(
                lahan=lahan,
                hasil_pemeriksaan=hasil,
                tanaman=kandidat.tanaman,
                tujuan=tujuan,
                skor=kandidat.skor,
                alasan=kandidat.alasan,
                input_snapshot=kandidat.input_snapshot,
                data_lingkungan=kandidat.data_lingkungan,
                kelengkapan_data=kandidat.kelengkapan_data,
                versi_aturan=kandidat.versi_aturan,
            )
            snapshot.full_clean()
            snapshot.save()

            plan = ManagementPlan(
                pemilik=request.user,
                lahan=lahan,
                rekomendasi=snapshot,
                **data_rencana,
            )
            plan.full_clean()
            plan.save()
    except DjangoValidationError as exc:
        details = getattr(exc, "message_dict", exc.messages)
        return _invalid("Rencana tidak dapat disimpan.", details)
    except IntegrityError:
        return Response(
            {"error": "Rencana tidak dapat disimpan. Coba muat ulang."},
            status=status.HTTP_409_CONFLICT,
        )

    return Response(
        ManagementPlanDetailSerializer(plan).data,
        status=status.HTTP_201_CREATED,
    )


@never_cache
@api_view(["GET"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def rekomendasi_lahan(request, lahan_id):
    query = RecommendationQuerySerializer(data=request.query_params)
    if not query.is_valid():
        return _invalid("Parameter hasil dan tujuan wajib valid.", query.errors)

    lahan = Lahan.objects.filter(
        owner=request.user,
        diarsipkan=False,
        pk=lahan_id,
    ).first()
    if lahan is None:
        return _not_found("Lahan tidak ditemukan.")

    hasil = (
        HasilPemeriksaan.objects.select_related("lahan").prefetch_related(
            "nutrient_measurements"
        )
        .filter(
            pk=query.validated_data["hasil"],
            status_hasil=HasilPemeriksaan.StatusHasil.FINAL,
        )
        .first()
    )
    if hasil is None:
        return _not_found("Hasil pemeriksaan tidak ditemukan.")
    if hasil.lahan_id != lahan.pk:
        return _invalid(
            "Hasil pemeriksaan tidak sesuai dengan lahan yang dipilih."
        )

    tujuan = ManagementGoal.objects.filter(
        pk=query.validated_data["tujuan"]
    ).first()
    if tujuan is None:
        return _not_found("Tujuan pengelolaan tidak ditemukan.")
    if not tujuan.aktif:
        return _invalid("Tujuan pengelolaan sudah tidak aktif.")

    try:
        data = calculate_recommendations(
            lahan=lahan,
            hasil_pemeriksaan=hasil,
            tujuan=tujuan,
        )
    except RecommendationInputError as exc:
        return _invalid(str(exc))

    payload = RecommendationResponseSerializer(
        {
            "lahan": lahan,
            "hasil": hasil,
            "tujuan": tujuan,
            **data,
        }
    ).data
    return Response(payload)


@never_cache
@api_view(["GET", "POST"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def daftar_rencana(request):
    if request.method == "POST":
        return _buat_rencana(request)

    query = ManagementPlanFilterSerializer(data=request.query_params)
    if not query.is_valid():
        return _invalid("Filter status tidak valid.", query.errors)

    plans = ManagementPlan.objects.filter(pemilik=request.user).select_related(
        "lahan",
        "rekomendasi",
        "rekomendasi__tanaman",
        "rekomendasi__tujuan",
    )
    selected_status = query.validated_data.get("status")
    if selected_status:
        plans = plans.filter(status=selected_status)

    payload = ManagementPlanListResponseSerializer({"results": plans}).data
    return Response(payload)


@never_cache
@transaction.atomic
@api_view(["GET", "PATCH", "DELETE"])
@authentication_classes(API_AUTH)
@permission_classes([IsPemilik])
def detail_rencana(request, pk):
    queryset = ManagementPlan.objects.select_related(
        "lahan",
        "rekomendasi",
        "rekomendasi__tanaman",
        "rekomendasi__tujuan",
        "rekomendasi__hasil_pemeriksaan",
    ).filter(pk=pk, pemilik=request.user)
    if request.method == "GET":
        plan = queryset.first()
    else:
        plan = queryset.select_for_update().first()
    if plan is None:
        return _not_found("Rencana pengelolaan tidak ditemukan.")

    if request.method == "DELETE":
        snapshot = plan.rekomendasi
        with transaction.atomic():
            plan.delete()
            snapshot.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    if request.method == "PATCH":
        changes = ManagementPlanUpdateSerializer(data=request.data)
        if not changes.is_valid():
            return _invalid("Data perubahan rencana tidak valid.", changes.errors)

        nilai = changes.validated_data
        area = nilai.get("luas_tanam_m2")
        if (
            area is not None
            and plan.lahan.luas_m2 is not None
            and area > plan.lahan.luas_m2
        ):
            return _invalid(
                "Luas tanam melebihi luas lahan.",
                {"luas_tanam_m2": ["Luas tanam tidak boleh melebihi luas lahan."]},
            )
        if plan.status == ManagementPlan.Status.SELESAI and any(
            field != "status" for field in nilai
        ):
            return Response(
                {"error": "Rencana selesai tidak dapat diubah lagi."},
                status=status.HTTP_409_CONFLICT,
            )

        if "status" in nilai:
            urutan_status = [
                ManagementPlan.Status.DIRENCANAKAN,
                ManagementPlan.Status.BERJALAN,
                ManagementPlan.Status.SELESAI,
            ]
            if urutan_status.index(nilai["status"]) < urutan_status.index(
                plan.status
            ):
                return Response(
                    {"error": "Status rencana tidak dapat dimundurkan."},
                    status=status.HTTP_409_CONFLICT,
                )

        for field, value in nilai.items():
            setattr(plan, field, value)
        try:
            plan.full_clean()
        except DjangoValidationError as exc:
            details = getattr(exc, "message_dict", exc.messages)
            return _invalid("Perubahan rencana tidak valid.", details)

        plan.save()
        return Response(ManagementPlanDetailSerializer(plan).data)

    return Response(ManagementPlanDetailSerializer(plan).data)
