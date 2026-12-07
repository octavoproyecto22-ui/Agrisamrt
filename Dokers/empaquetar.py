"""Empaqueta exclusivamente las fuentes de Docker, sin secretos ni backups."""
import hashlib
from pathlib import Path
import tarfile

root = Path(__file__).resolve().parent
output = root.parent / ".local" / "agrismart-replica.tar.gz"
output.parent.mkdir(exist_ok=True)


def permissions(info):
    info.uid = info.gid = 0
    info.uname = info.gname = "root"
    info.mode = 0o755 if info.isdir() or info.name.endswith(".sh") else 0o644
    return info


with tarfile.open(output, "w:gz") as archive:
    for name in ("agrismart-replica", "agrismart-replica/Dokers"):
        directory = tarfile.TarInfo(name)
        directory.type = tarfile.DIRTYPE
        archive.addfile(permissions(directory))
    for file in sorted(root.rglob("*")):
        rel = file.relative_to(root)
        if file.is_symlink() or not (file.is_file() or file.is_dir()):
            continue
        if any(p in ("__pycache__", ".pytest_cache", "estado", ".git") for p in rel.parts):
            continue
        if (file.name.startswith(".env") and file.name != ".env.example") or ".bak" in file.name:
            continue
        if file.name.endswith((".tar.gz", ".pyc", ".sqlite", ".pem", ".key")):
            continue
        archive.add(file, arcname="agrismart-replica/Dokers/" + rel.as_posix(), recursive=False, filter=permissions)
digest = hashlib.sha256(output.read_bytes()).hexdigest()
print(f"Paquete: {output}")
print(f"SHA256: {digest}")
