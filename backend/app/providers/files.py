import hashlib
import io
import mimetypes
import socket
import struct
import subprocess
import tempfile
import zipfile
from pathlib import Path
import boto3
from botocore.config import Config
from ..config import settings


class FileFailure(Exception):
    pass


class ClamAV:
    def scan(self, data):
        try:
            with socket.create_connection((settings().clamav_host, settings().clamav_port), timeout=10) as connection:
                connection.settimeout(60)
                connection.sendall(b"zINSTREAM\0")
                for offset in range(0, len(data), 65536):
                    chunk = data[offset:offset+65536]
                    connection.sendall(struct.pack("!I", len(chunk)) + chunk)
                connection.sendall(struct.pack("!I", 0))
                response = bytearray()
                while len(response) < 4096:
                    chunk = connection.recv(1024)
                    if not chunk:
                        break
                    response.extend(chunk)
                    if b"\0" in chunk:
                        break
            if b"FOUND" in response:
                return "infected"
            if b"stream: OK" in response:
                return "clean"
            raise FileFailure("antivirus_invalid_response")
        except OSError as exc:
            raise FileFailure("antivirus_unavailable") from exc


def safe_filename(name):
    return Path(name.replace("\\", "/")).name.replace("\x00", "")[:200] or "attachment"


def detected_type(data, filename):
    suffix = Path(filename).suffix.casefold()
    if suffix in {".exe", ".com", ".bat", ".cmd", ".ps1", ".js", ".vbs", ".scr", ".msi", ".dll", ".sh", ".html", ".svg", ".zip", ".rar", ".7z", ".docm"} or data[:2] in {b"MZ", b"#!"} or data[:4] == b"\x7fELF":
        raise FileFailure("executable_or_unsupported_archive")
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data.startswith(b"PK\x03\x04") and suffix == ".docx":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 1000 or sum(x.file_size for x in entries) > 40*1024*1024:
                raise FileFailure("document_expansion_limit")
            if "word/document.xml" not in archive.namelist() or any("vbaProject" in x.filename or "embeddings/" in x.filename for x in entries):
                raise FileFailure("unsafe_office_document")
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"ID3") or data[:2] in {b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"}:
        return "audio/mpeg"
    if len(data) > 12 and data[4:8] == b"ftyp":
        return "audio/mp4"
    if suffix == ".txt":
        data.decode("utf8")
        return "text/plain"
    raise FileFailure("unsupported_file_signature")


class ObjectStore:
    def client(self, public=False):
        return boto3.client("s3", endpoint_url=settings().s3_public_endpoint if public else settings().s3_endpoint,
                            aws_access_key_id=settings().s3_access_key, aws_secret_access_key=settings().s3_secret_key,
                            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}, connect_timeout=5, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"}))

    def put(self, key, data, mime):
        self.client().put_object(Bucket=settings().s3_bucket, Key=key, Body=data, ContentType=mime,
                                 ServerSideEncryption="AES256")

    def signed_url(self, key, filename, inline=False):
        disposition = "inline" if inline else "attachment"
        # Only ASCII fallback in the signed header; opaque object key carries no original filename.
        safe = safe_filename(filename).encode("ascii", "ignore").decode().replace('"', "").replace("\r", "").replace("\n", "")
        return self.client(public=True).generate_presigned_url("get_object", Params={"Bucket": settings().s3_bucket, "Key": key,
            "ResponseContentDisposition": f'{disposition}; filename="{safe}"'}, ExpiresIn=120)

    def delete(self, key):
        self.client().delete_object(Bucket=settings().s3_bucket, Key=key)


class Extractor:
    def extract(self, data, mime):
        if mime == "text/plain":
            text = data.decode("utf8")[:100000]
            return text, [{"page": 1, "text": text}]
        if mime.endswith("wordprocessingml.document"):
            from docx import Document
            doc = Document(io.BytesIO(data))
            parts = [p.text for p in doc.paragraphs]
            parts += [" | ".join(c.text for c in row.cells) for table in doc.tables for row in table.rows]
            text = "\n".join(parts)[:100000]
            return text, [{"page": None, "text": text}]
        with tempfile.TemporaryDirectory(prefix="inbox-extract-") as temporary:
            directory = Path(temporary)
            if mime == "application/pdf" or mime.startswith("image/"):
                import pymupdf
                doc = pymupdf.open(stream=data, filetype="pdf" if mime == "application/pdf" else mime.split("/")[1])
                if len(doc) > 50:
                    raise FileFailure("page_limit")
                if mime == "application/pdf" and (doc.is_encrypted or any(doc.embfile_count() for _ in [0])):
                    raise FileFailure("encrypted_or_embedded_document")
                pages = []
                for index, page in enumerate(doc):
                    text = page.get_text()
                    if not text.strip():
                        if page.rect.width * page.rect.height > 100_000_000:
                            raise FileFailure("image_dimensions_limit")
                        image = directory / f"page-{index}.png"
                        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5))
                        if pixmap.width * pixmap.height > 30_000_000:
                            raise FileFailure("image_dimensions_limit")
                        pixmap.save(str(image))
                        try:
                            result = subprocess.run(["tesseract", str(image), "stdout", "-l", "fra+eng+ara"], capture_output=True, check=True, timeout=45)
                            text = result.stdout.decode("utf8", errors="replace")
                        except (OSError, subprocess.SubprocessError) as exc:
                            raise FileFailure("ocr_unavailable") from exc
                    pages.append({"page": index+1, "text": text[:20000]})
                return "\n".join(p["text"] for p in pages)[:100000], pages
            if mime.startswith("audio/"):
                source, wave, output = directory / "audio", directory / "audio.wav", directory / "transcript"
                source.write_bytes(data)
                try:
                    subprocess.run(["ffmpeg", "-nostdin", "-i", str(source), "-t", "600", "-ar", "16000", "-ac", "1", str(wave)], capture_output=True, check=True, timeout=60)
                    subprocess.run([settings().whisper_binary, "-m", settings().whisper_model, "-f", str(wave), "-l", "auto", "-otxt", "-of", str(output)], capture_output=True, check=True, timeout=180)
                    text = output.with_suffix(".txt").read_text(encoding="utf8")[:100000]
                    return text, [{"page": None, "text": text, "kind": "transcription"}]
                except (OSError, subprocess.SubprocessError) as exc:
                    raise FileFailure("transcription_unavailable") from exc
        raise FileFailure("extraction_unsupported")


def get_scanner():
    return ClamAV()


def get_storage():
    return ObjectStore()


def get_extractor():
    if settings().document_service_url:
        from .document_service import RemoteExtractor
        return RemoteExtractor()
    return Extractor()
