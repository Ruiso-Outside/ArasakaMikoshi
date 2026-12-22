"""Gravacao de arquivos que nao deixa um arquivo pela metade.

`Path.write_text` esvazia o arquivo antes de escrever: se o app ou o PC cair nesse instante, a conversa (ou as
configuracoes) some; e quem ler no mesmo instante encontra um arquivo vazio. Aqui o texto vai para um arquivo ao lado,
que so entao toma o lugar do antigo.
"""
import os
import time
import uuid
from pathlib import Path


def write_text(path, text, sync=True):
    """Troca o conteudo de `path` de uma vez. sync: garante que chegou ao disco (queda de energia)."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            if sync:
                f.flush()
                os.fsync(f.fileno())
        for i in range(20):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:  # Windows: alguem esta lendo o arquivo (ou o antivirus) neste instante
                if i == 19:
                    raise
                time.sleep(0.05)
    finally:
        tmp.unlink(missing_ok=True)
