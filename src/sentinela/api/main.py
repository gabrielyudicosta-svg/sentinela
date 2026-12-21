"""A API pronta para rodar, lendo os dados e o modelo das pastas padrão.

    uv run uvicorn sentinela.api.main:app --reload

Para usar outras pastas, defina `SENTINELA_DATA` e `SENTINELA_MODEL`. Para o dossiê com
IA, coloque `GEMINI_API_KEY=...` no arquivo `.env` da raiz do projeto (ele nunca vai para
o git). Sem a chave, o dossiê sai pelo modelo pronto.
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

from sentinela.api.app import create_app
from sentinela.api.scorer import Scorer
from sentinela.case.writer import Complete, gemini_complete


def load_dotenv(path: str | Path = ".env") -> None:
    """Lê `CHAVE=valor` do arquivo .env, sem sobrescrever o que já está no ambiente."""
    file = Path(path)
    if not file.exists():
        return
    for line in file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


@cache
def get_scorer() -> Scorer:
    return Scorer.from_paths(
        os.environ.get("SENTINELA_DATA", "data/raw/small"),
        os.environ.get("SENTINELA_MODEL", "models/small"),
    )


@cache
def get_complete() -> Complete | None:
    return gemini_complete()


load_dotenv()
app = create_app(get_scorer, warm_up=True, get_complete=get_complete)
