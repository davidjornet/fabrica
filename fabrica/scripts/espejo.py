#!/usr/bin/env python3
"""Copia la conversación de Claude Code al proyecto para que el director pueda leerla.

Se ejecuta al terminar cada respuesta y al cerrar la sesión. Solo actúa en proyectos con la fábrica
instalada (los que tienen la carpeta `.fabrica/`). Destino: `.fabrica/conversaciones/`, que git
ignora. Nunca falla hacia fuera: si algo va mal, no hace nada.
"""

import json
import os
import shutil
import sys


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
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copyfile(src, os.path.join(dst_dir, f"{sid}.jsonl"))
    lines = []
    with open(src, encoding="utf8", errors="replace") as fh:
        for raw in fh:
            try:
                ev = json.loads(raw)
            except Exception:
                continue
            msg = ev.get("message") or {}
            role = msg.get("role") or ev.get("type")
            if role not in ("user", "assistant"):
                continue
            content = msg.get("content")
            texts = []
            if isinstance(content, str):
                texts.append(content)
            elif isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    if part.get("type") == "text":
                        texts.append(part.get("text", ""))
                    elif part.get("type") == "tool_use":
                        shown = json.dumps(part.get("input", {}), ensure_ascii=False)[:600]
                        texts.append(f"[herramienta: {part.get('name')}] {shown}")
            text = "\n".join(x for x in texts if x and x.strip())
            if text:
                lines.append(f"## {role} · {ev.get('timestamp', '')}\n\n{text}\n")
    with open(os.path.join(dst_dir, f"{sid}.md"), "w", encoding="utf8") as out:
        out.write(f"# Sesión {sid}\n\n" + "\n".join(lines))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        pass
    sys.exit(0)
