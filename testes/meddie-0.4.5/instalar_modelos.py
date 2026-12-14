"""Instalador explícito de modelos offline. Não é executado durante o chat."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import time
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
MODELS = {
    "base": ("ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66", "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9"),
    "tiny": ("d90ca5fe260221311c53c58e660288d3deb8d356", "dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1"),
    "small": ("536b0662742c02347bc0e980a01041f333bce120", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
}
HELENA = "https://huggingface.co/brunodbarros/piper-tts-pt_BR-helena-medium/resolve/6788f423a3b8af669f19b7155b5070df3d35c00e/"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"


def files():
    for name, (rev, sha) in MODELS.items():
        url = f"https://huggingface.co/Systran/faster-whisper-{name}/resolve/{rev}/"
        for leaf in ("config.json", "tokenizer.json", "vocabulary.txt", "model.bin"):
            yield f"whisper-{name}/{leaf}", url + leaf, sha if leaf == "model.bin" else None
    for leaf in ("pt_BR-helena-medium.onnx.json", "pt_BR-helena-medium.onnx"):
        sha = "4b0c1da4abe96fdecbf3c581d4f14d6411fdc0600838b824453680387b36a5e4"
        yield "helena/" + leaf, HELENA + leaf, sha if leaf.endswith(".onnx") else None
    for leaf in ("kokoro-v1.0.int8.onnx", "voices-v1.0.bin"):
        yield "kokoro/" + leaf, KOKORO + leaf, None


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def install(directory):
    lock = ROOT / "modelos.sha256.json"
    expected = json.loads(lock.read_text(encoding="utf-8")) if lock.exists() else {}
    checks = {}
    failed = []
    for rel, url, known in files():
        path = directory / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        target = known or expected.get(rel)
        if path.is_file() and target and digest(path) == target:
            checks[rel] = target
            continue
        part = path.with_suffix(path.suffix + ".part")
        print(rel, flush=True)
        for attempt in range(3):
            try:
                with urlopen(url, timeout=80) as src, part.open("wb") as dest:
                    shutil.copyfileobj(src, dest, 1024 * 1024)
                checksum = digest(part)
                if not part.stat().st_size or (target and checksum != target):
                    raise ValueError("integridade inválida")
                part.replace(path)
                checks[rel] = checksum
                break
            except (OSError, ValueError) as exc:
                part.unlink(missing_ok=True)
                print(type(exc).__name__, getattr(exc, "code", ""), flush=True)
                if attempt < 2:
                    time.sleep(2)
                else:
                    failed.append(rel)
    if failed:
        raise SystemExit("Falhas: " + ", ".join(failed))
    if not lock.exists():
        lock.write_text(json.dumps(checks, indent=2), encoding="utf-8")
    print("Modelos verificados.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destino", type=Path, default=ROOT / "models")
    install(parser.parse_args().destino)

