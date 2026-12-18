"""Funções e caminhos usados por vários scripts."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

RAIZ = Path(__file__).resolve().parent.parent
RAW = RAIZ / "data" / "raw"
PROCESSADOS = RAIZ / "data" / "processed.json"
CONTENT = RAIZ / "content"
REVISAO = CONTENT / "revisao"
FUSO = ZoneInfo("America/Sao_Paulo")


def ler_json(caminho, padrao=None):
    caminho = Path(caminho)
    if not caminho.exists():
        return padrao
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def salvar_json(caminho, dados):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    tmp = caminho.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, caminho)


def pasta_semana(temporada, tipo, semana):
    """Semana 1-18 da temporada regular vira 'semana-07'; playoffs viram 'playoffs-1'."""
    nome = f"semana-{int(semana):02d}" if int(tipo) == 2 else f"playoffs-{int(semana)}"
    return RAW / str(temporada) / nome


def agora_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def para_brasilia(iso_utc):
    """'2026-11-22T18:00Z' -> datetime no horário de Brasília."""
    iso = iso_utc.replace("Z", "+00:00")
    if len(iso) == len("2026-11-22T18:00+00:00"):
        iso = iso.replace("+00:00", ":00+00:00")
    return datetime.fromisoformat(iso).astimezone(FUSO)


def ler_processados():
    proc = ler_json(PROCESSADOS, {})
    for chave in ("jogos", "semanas", "noticias"):
        proc.setdefault(chave, {})
    return proc


def todos_os_jogos():
    """Todos os jogos coletados, do mais recente para o mais antigo."""
    jogos = [ler_json(p) for p in RAW.glob("*/*/jogo-*.json")]
    return sorted(jogos, key=lambda j: j["data_utc"], reverse=True)


def chave_semana(temporada, tipo, semana):
    return f"{temporada}-{'s' if int(tipo) == 2 else 'p'}{int(semana):02d}"
