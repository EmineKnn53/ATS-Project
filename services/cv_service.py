"""ESE ATS CV dosyasi depolama servisi."""

import os
from uuid import uuid4

from supabase import create_client
from werkzeug.utils import secure_filename


MAX_CV_SIZE = 5 * 1024 * 1024


class CVServiceError(ValueError):
    """CV islemlerinde olusan hata."""


def _get_bucket():
    """Ozel Supabase Storage alanina baglanir."""
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SECRET_KEY")
    bucket = os.getenv(
        "SUPABASE_STORAGE_BUCKET",
        "candidate-cvs",
    )

    if not url or not key:
        raise CVServiceError(
            "CV depolama ayarlari eksik."
        )

    client = create_client(url, key)
    return client.storage.from_(bucket)


def validate_cv(file):
    """CV dosyasinin adini, boyutunu ve PDF imzasini kontrol eder."""
    if file is None or not file.filename:
        raise CVServiceError("CV dosyasi zorunludur.")

    original_name = secure_filename(file.filename)

    if not original_name.lower().endswith(".pdf"):
        raise CVServiceError(
            "Yalnizca PDF dosyalari yuklenebilir."
        )

    if len(original_name) > 255:
        raise CVServiceError("CV dosya adi cok uzun.")

    content = file.stream.read(MAX_CV_SIZE + 1)

    if not content:
        raise CVServiceError("CV dosyasi bos olamaz.")

    if len(content) > MAX_CV_SIZE:
        raise CVServiceError(
            "CV dosyasi en fazla 5 MB olabilir."
        )

    if not content.startswith(b"%PDF-"):
        raise CVServiceError(
            "Gecerli bir PDF dosyasi yukleyiniz."
        )

    return original_name, content


def upload_cv(candidate_id, file):
    """CV dosyasini ozel depolama alanina yukler."""
    original_name, content = validate_cv(file)

    path = f"{candidate_id}/{uuid4().hex}.pdf"

    try:
        bucket = _get_bucket()

        bucket.upload(
            path=path,
            file=content,
            file_options={
                "content-type": "application/pdf",
                "upsert": "false",
            },
        )

    except CVServiceError:
        raise

    except Exception as exc:
        raise CVServiceError(
            "CV dosyasi yuklenemedi."
        ) from exc

    return path, original_name


def delete_cv(path):
    """Gereksiz veya basarisiz basvuruya ait CV'yi siler."""
    try:
        _get_bucket().remove([path])

    except Exception as exc:
        raise CVServiceError(
            "CV dosyasi silinemedi."
        ) from exc


def download_cv(path):
    """Yetkisi onceden dogrulanmis basvurunun PDF icerigini getirir."""
    if not isinstance(path, str) or not path.strip():
        raise CVServiceError("CV dosya yolu gecersiz.")

    try:
        content = _get_bucket().download(path)
    except CVServiceError:
        raise
    except Exception as exc:
        raise CVServiceError("CV dosyasi getirilemedi.") from exc

    if (
        not isinstance(content, bytes)
        or len(content) > MAX_CV_SIZE
        or not content.startswith(b"%PDF-")
    ):
        raise CVServiceError("CV dosyasi gecersiz.")

    return content