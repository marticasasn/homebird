"""Directorios dedicados de confianza configurados por el operador."""
import os
import shutil
import stat
import tempfile
from contextlib import ExitStack
from pathlib import Path


def roots(ctx):
    paths = []
    for key in ("media_dir", "export_dir"):
        value = ctx.options.get(key)
        if not isinstance(value, str) or not Path(value).is_absolute():
            raise ValueError("Configura media_dir y export_dir absolutos")
        path = Path(value).resolve(strict=True)
        if not path.is_dir() or path == path.parent:
            raise ValueError("Directorio inválido")
        paths.append(path)
    if any(a == b or a in b.parents for a, b in (paths, paths[::-1])):
        raise ValueError("Separa los directorios")
    return paths


def source(root, name):
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts) or "\\" in name:
        raise ValueError("Ruta no permitida")
    if os.name == "nt":
        return windows_source(root, parts)
    fd = os.open(root, os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        file = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    finally:
        os.close(fd)
    stream = os.fdopen(file, "rb")
    if not stat.S_ISREG(os.fstat(file).st_mode):
        stream.close()
        raise ValueError("Medio inválido")
    return stream


def export_post(ctx, payload):
    media, destination = roots(ctx)
    if payload["roots"] != [str(media), str(destination)]:
        raise ValueError("Configuración modificada")
    post = payload["post"]
    with ExitStack() as stack:
        files = [(Path(name).name, stack.enter_context(source(media, name)))
                 for name in post["media"]]
        folder = Path(tempfile.mkdtemp(prefix="studio-", dir=destination))
        for index, (name, src) in enumerate(files, 1):
            with (folder / f"{index:03}-{name}").open("xb") as dst:
                shutil.copyfileobj(src, dst)
    (folder / "caption.txt").write_text(post["caption"], encoding="utf8")
    (folder / "hashtags.txt").write_text(" ".join(post["hashtags"]), encoding="utf8")
    checklist = (f"Post {post['id']} · {post['type']} · {post['planned'] or 'Sin fecha'}\n"
                 "[ ] Verificar cuenta y aprobación del cliente\n"
                 "[ ] Revisar archivos, orden, texto y etiquetas\n"
                 "[ ] Publicar manualmente y actualizar estado\n")
    (folder / "checklist.txt").write_text(checklist, encoding="utf8")
    return str(folder)


def windows_source(root, parts):
    path = root
    for part in parts:
        reserved = os.path.isreserved(part) if hasattr(os.path, "isreserved") else Path(part).is_reserved()
        if ":" in part or part.rstrip(" .") != part or reserved:
            raise ValueError("invalid_path")
        path /= part
        if getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("invalid_path")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or not path.resolve().is_relative_to(root):
        raise ValueError("invalid_media")
    stream = path.open("rb")
    if not os.path.samestat(info, os.fstat(stream.fileno())):
        stream.close()
        raise ValueError("media_changed")
    return stream
