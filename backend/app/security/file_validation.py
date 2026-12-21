"""Validación segura de archivos subidos (imágenes, Excel .xlsx) y rutas locales."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
import zipfile

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

UPLOAD_CHUNK_SIZE = 64 * 1024  # 64 KB
MAX_XLSX_UNCOMPRESSED_RATIO = 10
MAX_IMAGE_PIXELS_SAFE = 25_000_000  # ~5000x5000 px contra decompression bombs

# Mapeo de extensiones permitidas -> formatos Pillow esperados
_EXT_TO_PIL_FORMATS: dict[str, set[str]] = {
    ".jpg": {"JPEG"},
    ".jpeg": {"JPEG"},
    ".png": {"PNG"},
    ".webp": {"WEBP"},
    ".gif": {"GIF"},
}

_ZIP_MAGIC_PREFIXES = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def _tiene_magic_bytes_imagen(contenido: bytes, ext: str) -> bool:
    if ext in {".jpg", ".jpeg"}:
        return contenido.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return contenido.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".webp":
        return len(contenido) >= 12 and contenido[:4] == b"RIFF" and contenido[8:12] == b"WEBP"
    if ext == ".gif":
        return contenido.startswith((b"GIF87a", b"GIF89a"))
    return False


def _validar_bytes_imagen(contenido: bytes, ext: str) -> None:
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo de imagen está vacío")

    if not _tiene_magic_bytes_imagen(contenido, ext):
        raise HTTPException(
            status_code=400,
            detail="El contenido del archivo no coincide con el formato de imagen declarado.",
        )

    formatos_esperados = _EXT_TO_PIL_FORMATS.get(ext, set())
    prev_max_pixels = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS_SAFE
    try:
        with Image.open(BytesIO(contenido)) as img:
            formato_real = (img.format or "").upper()
            img.verify()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise HTTPException(
            status_code=400,
            detail="El archivo no es una imagen válida o está corrupto.",
        ) from exc
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max_pixels

    if formato_real not in formatos_esperados:
        raise HTTPException(
            status_code=400,
            detail="El formato interno de la imagen no coincide con la extensión permitida.",
        )


def leer_y_validar_imagen_sync(
    imagen: UploadFile,
    *,
    allowed_exts: set[str],
    max_bytes: int,
    ext_error_detail: str = "Formato de imagen no permitido.",
) -> tuple[bytes, str]:
    """Lee un UploadFile de imagen en chunks, aplicando tope de tamaño y validación real (magic bytes + Pillow)."""
    filename = (imagen.filename or "").strip()
    ext = Path(filename).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(status_code=400, detail=ext_error_detail)

    buffer = bytearray()
    while True:
        chunk = imagen.file.read(UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=400,
                detail=f"La imagen supera el tamaño máximo permitido de {max_mb} MB",
            )

    contenido = bytes(buffer)
    _validar_bytes_imagen(contenido, ext)
    return contenido, ext


async def leer_y_validar_imagen_async(
    imagen: UploadFile,
    *,
    allowed_exts: set[str],
    max_bytes: int,
    ext_error_detail: str = "Formato de imagen no permitido.",
) -> tuple[bytes, str]:
    """Versión asíncrona de lectura por chunks y validación real de imágenes."""
    filename = (imagen.filename or "").strip()
    ext = Path(filename).suffix.lower()
    if ext not in allowed_exts:
        raise HTTPException(status_code=400, detail=ext_error_detail)

    buffer = bytearray()
    while True:
        chunk = await imagen.read(UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=400,
                detail=f"La imagen supera el tamaño máximo permitido de {max_mb} MB",
            )

    contenido = bytes(buffer)
    _validar_bytes_imagen(contenido, ext)
    return contenido, ext


async def leer_y_validar_xlsx(
    archivo: UploadFile,
    *,
    max_bytes: int,
) -> bytes:
    """Lee un archivo .xlsx por chunks, valida magic bytes ZIP/OOXML y previene zip-bombs."""
    filename = (archivo.filename or "").strip()
    if not filename or not filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=400,
            detail="El archivo debe ser un Excel con extensión .xlsx",
        )

    buffer = bytearray()
    while True:
        chunk = await archivo.read(UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > max_bytes:
            max_mb = max_bytes // (1024 * 1024)
            raise HTTPException(
                status_code=413,
                detail=f"El archivo Excel supera el tamaño máximo permitido de {max_mb} MB.",
            )

    contenido = bytes(buffer)
    if not contenido:
        raise HTTPException(status_code=400, detail="El archivo Excel está vacío.")

    if not contenido.startswith(_ZIP_MAGIC_PREFIXES):
        raise HTTPException(
            status_code=400,
            detail="El archivo no tiene una firma válida de libro Excel (.xlsx / OOXML).",
        )

    max_uncompressed = max_bytes * MAX_XLSX_UNCOMPRESSED_RATIO
    try:
        with zipfile.ZipFile(BytesIO(contenido), "r") as zf:
            nombres = zf.namelist()
            if "[Content_Types].xml" not in nombres:
                raise HTTPException(
                    status_code=400,
                    detail="El archivo no contiene una estructura OOXML (.xlsx) válida.",
                )
            total_descomprimido = sum(info.file_size for info in zf.infolist())
            if total_descomprimido > max_uncompressed:
                raise HTTPException(
                    status_code=413,
                    detail="El archivo Excel descomprimido excede el límite seguro permitido.",
                )
    except HTTPException:
        raise
    except zipfile.BadZipFile as exc:
        raise HTTPException(
            status_code=400,
            detail="El archivo .xlsx está corrupto o no es un ZIP/OOXML válido.",
        ) from exc

    return contenido


def validar_ruta_static_segura(url: str, static_dir: str) -> bool:
    """Valida que una ruta /static/... no contenga traversal y permanezca dentro de static_dir."""
    if not url.startswith("/static/"):
        return False
    lower = url.lower()
    if (
        ".." in url
        or "\\" in url
        or "\x00" in url
        or "%2e" in lower
        or "%2f" in lower
        or "%5c" in lower
    ):
        return False

    rel = url[len("/static/") :]
    if not rel or rel.startswith("/"):
        return False

    static_root = Path(static_dir).resolve()
    candidato = (static_root / rel).resolve()
    return candidato != static_root and candidato.is_relative_to(static_root)


def resolver_ruta_borrado_imagen_local(imagen_url: str | None, images_dir: str) -> Path | None:
    """Resuelve de forma segura una ruta de archivo dentro de images_dir para borrado."""
    if not imagen_url or not imagen_url.startswith("/static/images/"):
        return None
    lower = imagen_url.lower()
    if (
        ".." in imagen_url
        or "\\" in imagen_url
        or "\x00" in imagen_url
        or "%2e" in lower
        or "%2f" in lower
        or "%5c" in lower
    ):
        return None

    rel = imagen_url[len("/static/images/") :]
    if not rel or rel.startswith("/") or "/" in rel:
        return None

    images_root = Path(images_dir).resolve()
    candidato = (images_root / rel).resolve()
    if candidato == images_root or not candidato.is_relative_to(images_root):
        return None
    return candidato
