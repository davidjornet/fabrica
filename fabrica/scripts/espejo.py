#!/usr/bin/env python3
"""Copia la conversación de Claude Code al proyecto para que el director pueda leerla.

Se ejecuta al terminar cada respuesta y al cerrar la sesión. Solo actúa en proyectos con la fábrica
instalada (los que tienen la carpeta `.fabrica/`). Destino: `.fabrica/conversaciones/`, que git
ignora. Cada vez añade solo lo nuevo, y borra las copias de más de DIAS días: el original lo guarda
Claude Code. Nunca falla hacia fuera: si algo va mal, no hace nada.
"""

import json
import os
import sys
import time

DIAS = 14


def legible(raw: bytes) -> str:
    """Una línea de la conversación, en texto; vacía si no es algo que se haya dicho."""
    try:
        ev = json.loads(raw)
        msg = ev.get("message") or {}
        role = msg.get("role") or ev.get("type")
    except Exception:
        return ""
    if role not in ("user", "assistant"):
        return ""
    content = msg.get("content")
    texts = []
    if isinstance(content, str):
        texts.append(content)
    elif isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") == "text":
                texts.append(part.get("text") or "")
            elif part.get("type") == "tool_use":
                shown = json.dumps(part.get("input", {}), ensure_ascii=False)[:600]
                texts.append(f"[herramienta: {part.get('name')}] {shown}")
    text = "\n".join(x for x in texts if x and x.strip())
    return f"## {role} · {ev.get('timestamp', '')}\n\n{text}\n\n" if text else ""


def leido(path: str) -> int:
    try:
        with open(path, encoding="utf8") as fh:
            return max(0, int(fh.read()))
    except (OSError, ValueError):
        return 0


def limpiar(folder: str, sid: str) -> None:
    """Borra las copias antiguas y las copias en bruto que dejaban las versiones anteriores."""
    limit = time.time() - DIAS * 86400
    for entry in os.scandir(folder):
        if not entry.is_file(follow_symlinks=False):
            continue
        stem, ext = os.path.splitext(entry.name)
        if ext not in (".md", ".jsonl", ".pos"):
            continue
        if ext == ".jsonl" or (stem != sid and entry.stat(follow_symlinks=False).st_mtime < limit):
            os.unlink(entry.path)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except Exception:
        return
    src = data.get("transcript_path")
    sid = "".join(c for c in str(data.get("session_id", "sesion")) if c.isalnum() or c in "-_") or "sesion"
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    base = os.path.join(root, ".fabrica")
    if not src or not os.path.isfile(src) or not os.path.isdir(base) or os.path.islink(base):
        return
    dst_dir = os.path.join(base, "conversaciones")
    if os.path.islink(dst_dir):
        return
    os.makedirs(dst_dir, exist_ok=True)
    copy, mark = os.path.join(dst_dir, f"{sid}.md"), os.path.join(dst_dir, f"{sid}.pos")
    start = leido(mark) if os.path.isfile(copy) else 0
    if start > os.path.getsize(src):
        start = 0  # la conversación se ha reescrito: se copia entera
    with open(src, "rb") as fh:
        fh.seek(start)
        new = fh.read()
    new = new[: new.rfind(b"\n") + 1]  # una línea a medio escribir se deja para la próxima
    with open(copy, "a" if start else "w", encoding="utf8") as out:
        if not start:
            out.write(f"# Sesión {sid}\n\n")
        out.writelines(legible(raw) for raw in new.split(b"\n"))
    with open(mark, "w", encoding="utf8") as out:
        out.write(str(start + len(new)))
    limpiar(dst_dir, sid)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
