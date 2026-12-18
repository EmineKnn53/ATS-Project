"""ESE ATS CV servisinin bagimsiz otomatik testleri."""

from io import BytesIO
from unittest.mock import Mock
import re

import pytest
from werkzeug.datastructures import FileStorage

from services import cv_service as cv

PDF = b"%PDF-1.4\n%%EOF\n"


def _file(name="test.pdf", content=PDF):
    return FileStorage(stream=BytesIO(content), filename=name)


@pytest.fixture(autouse=True)
def storage_client(monkeypatch):
    """Gercek Supabase baglantisini tum testlerde engeller."""
    client = Mock()
    factory = Mock(return_value=client)
    monkeypatch.setattr(cv, "create_client", factory)
    monkeypatch.setenv("SUPABASE_URL", "https://test.example")
    monkeypatch.setenv("SUPABASE_SECRET_KEY", "test-key")
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "test-cvs")
    return factory, client, client.storage.from_.return_value


@pytest.mark.parametrize("name", ["test.pdf", "TEST.PDF", "my cv.pdf"])
def test_valid_cv(name):
    filename, content = cv.validate_cv(_file(name))
    assert filename.lower().endswith(".pdf")
    assert content == PDF


def test_safe_filename():
    name, _ = cv.validate_cv(_file("../../my cv.pdf"))
    assert name == "my_cv.pdf"


@pytest.mark.parametrize("file", [None, _file("")])
def test_missing_cv(file):
    with pytest.raises(cv.CVServiceError, match="zorunludur"):
        cv.validate_cv(file)


@pytest.mark.parametrize("name", ["cv.docx", "cv.txt", "cv.pdf.exe", "cv"])
def test_invalid_extension(name):
    with pytest.raises(cv.CVServiceError, match="PDF"):
        cv.validate_cv(_file(name))


def test_filename_too_long():
    with pytest.raises(cv.CVServiceError, match="cok uzun"):
        cv.validate_cv(_file("a" * 252 + ".pdf"))


def test_empty_cv():
    with pytest.raises(cv.CVServiceError, match="bos"):
        cv.validate_cv(_file(content=b""))


def test_invalid_pdf_signature():
    with pytest.raises(cv.CVServiceError, match="Gecerli"):
        cv.validate_cv(_file(content=b"not a pdf"))


def test_exact_size_limit():
    content = PDF + b" " * (cv.MAX_CV_SIZE - len(PDF))
    assert cv.validate_cv(_file(content=content))[1] == content


def test_size_above_limit():
    content = PDF + b" " * (cv.MAX_CV_SIZE + 1 - len(PDF))
    with pytest.raises(cv.CVServiceError, match="5 MB"):
        cv.validate_cv(_file(content=content))


def test_configured_bucket(storage_client):
    factory, client, bucket = storage_client
    assert cv._get_bucket() is bucket
    factory.assert_called_once_with("https://test.example", "test-key")
    client.storage.from_.assert_called_once_with("test-cvs")


def test_default_bucket(monkeypatch, storage_client):
    monkeypatch.delenv("SUPABASE_STORAGE_BUCKET")
    cv._get_bucket()
    storage_client[1].storage.from_.assert_called_once_with("candidate-cvs")


@pytest.mark.parametrize("key", ["SUPABASE_URL", "SUPABASE_SECRET_KEY"])
def test_missing_config(key, monkeypatch, storage_client):
    monkeypatch.delenv(key)
    with pytest.raises(cv.CVServiceError, match="ayarlari eksik"):
        cv._get_bucket()
    storage_client[0].assert_not_called()


def test_upload_cv(storage_client):
    path, name = cv.upload_cv(42, _file("my cv.pdf"))
    assert re.fullmatch(r"42/[0-9a-f]{32}\.pdf", path)
    assert name == "my_cv.pdf"
    storage_client[2].upload.assert_called_once_with(
        path=path, file=PDF,
        file_options={"content-type": "application/pdf", "upsert": "false"},
    )


def test_upload_unique_paths():
    first, _ = cv.upload_cv(42, _file())
    second, _ = cv.upload_cv(42, _file())
    assert first != second


def test_invalid_upload_never_connects(storage_client):
    with pytest.raises(cv.CVServiceError):
        cv.upload_cv(42, _file("cv.txt"))
    storage_client[0].assert_not_called()


def test_upload_failure(storage_client):
    storage_client[2].upload.side_effect = RuntimeError("storage error")
    with pytest.raises(cv.CVServiceError, match="yuklenemedi"):
        cv.upload_cv(42, _file())


def test_upload_missing_config(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL")
    with pytest.raises(cv.CVServiceError, match="ayarlari eksik"):
        cv.upload_cv(42, _file())


def test_delete_cv(storage_client):
    cv.delete_cv("42/test.pdf")
    storage_client[2].remove.assert_called_once_with(["42/test.pdf"])


def test_delete_failure(storage_client):
    storage_client[2].remove.side_effect = RuntimeError("storage error")
    with pytest.raises(cv.CVServiceError, match="silinemedi"):
        cv.delete_cv("42/test.pdf")


def test_download_cv(storage_client):
    bucket = storage_client[2]
    bucket.download.return_value = PDF
    assert cv.download_cv("42/test.pdf") == PDF
    bucket.download.assert_called_once_with("42/test.pdf")


@pytest.mark.parametrize("path", [None, "", "   ", 42])
def test_invalid_download_path(path, storage_client):
    with pytest.raises(cv.CVServiceError, match="yolu gecersiz"):
        cv.download_cv(path)
    storage_client[0].assert_not_called()


@pytest.mark.parametrize("content", [None, "PDF", b"", b"invalid", bytearray(PDF)])
def test_invalid_download_content(content, storage_client):
    storage_client[2].download.return_value = content
    with pytest.raises(cv.CVServiceError, match="dosyasi gecersiz"):
        cv.download_cv("42/test.pdf")


def test_download_size_limit(storage_client):
    content = PDF + b" " * (cv.MAX_CV_SIZE - len(PDF))
    storage_client[2].download.return_value = content
    assert cv.download_cv("42/test.pdf") == content


def test_download_above_limit(storage_client):
    storage_client[2].download.return_value = PDF + b" " * cv.MAX_CV_SIZE
    with pytest.raises(cv.CVServiceError, match="dosyasi gecersiz"):
        cv.download_cv("42/test.pdf")


def test_download_failure(storage_client):
    storage_client[2].download.side_effect = RuntimeError("storage error")
    with pytest.raises(cv.CVServiceError, match="getirilemedi"):
        cv.download_cv("42/test.pdf")


def test_download_missing_config(monkeypatch):
    monkeypatch.delenv("SUPABASE_SECRET_KEY")
    with pytest.raises(cv.CVServiceError, match="ayarlari eksik"):
        cv.download_cv("42/test.pdf")