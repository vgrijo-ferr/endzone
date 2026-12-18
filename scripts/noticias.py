"""Triagem das notícias (sem IA): agrupa, dá importância e escolhe o que a rotina escreve.

Uso:
  python scripts/noticias.py            # mostra os assuntos dos últimos 3 dias, do mais importante
  python scripts/noticias.py --dias 7

Um "assunto" junta as notícias de várias fontes sobre o mesmo fato (mesmo
jogador e mesmo tipo, ou títulos muito parecidos, com até 48 h de diferença).
O id do assunto é o id da notícia mais antiga dele e não muda depois.

Importância (1 a 5), seguindo prompts/endzone.md:
  base: lesão ou transação 2; notícia geral 1
  +1 envolve quarterback (lesão ou transação)
  +1 fato grave: ruptura, temporada encerrada, IR, troca, demissão, suspensão
  +1 duas fontes diferentes; +1 de novo com três ou mais
  +1 Super Bowl, playoffs ou recorde
  resumão com mais de 3 times: no máximo 2
  +1 brasileiro na NFL (lista BRASILEIROS)
"""
import argparse
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.comum import RAW, ler_json  # noqa: E402

PASTA = RAW / "noticias"
ORDEM_STATUS = {"RUMOR": 0, "REPORTADO": 1, "CONFIRMADO": 2}
# Brasileiros na NFL (nome como aparece no elenco da ESPN). Atualize quando mudar.
BRASILEIROS = {"Cairo Santos"}
GRAVE = re.compile(r"\btorn\b|\btear\b|\bACL\b|achilles|season-ending|out for the season|"
                   r"\bIR\b|injured reserve|\btrade[sd]?\b|\bfired\b|\bsuspend", re.I)
GRANDE = re.compile(r"super bowl|playoff|\brecord\b", re.I)
PALAVRAS_VAZIAS = {"the", "a", "an", "to", "of", "in", "on", "for", "and", "with", "after",
                   "at", "is", "as", "his", "from", "by", "vs", "be", "will", "s"}
JANELA = timedelta(hours=48)


def _dt(iso):
    return datetime.strptime(iso, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def _palavras(titulo):
    return {w for w in re.findall(r"[a-z0-9']+", titulo.lower()) if w not in PALAVRAS_VAZIAS}


def carregar(dias=3, agora=None):
    """Notícias publicadas nos últimos `dias` dias (mais antigas primeiro)."""
    agora = agora or datetime.now(timezone.utc)
    corte = agora - timedelta(days=dias)
    itens = {}
    for arq in sorted(PASTA.glob("*.json")):
        for it in (ler_json(arq) or {}).get("itens", []):
            if _dt(it["publicado_utc"]) >= corte:
                itens[it["id"]] = it
    return sorted(itens.values(), key=lambda i: (i["publicado_utc"], i["id"]))


def _no_titulo(it):
    """Ids dos jogadores citados no título (a descrição de resumões cita muita gente)."""
    return {a["id"] for a in it["atletas"] if a["nome"] in it["titulo"]}


def _mesmo_assunto(a, grupo):
    """Mesmo jogador no título e mesmo tipo que a notícia que abriu o assunto (sem
    encadear de uma notícia para outra), ou título muito parecido com qualquer uma."""
    semente = grupo["itens"][0]
    if abs(_dt(a["publicado_utc"]) - _dt(semente["publicado_utc"])) <= JANELA \
            and a["tipo_provavel"] != "noticia_geral" \
            and a["tipo_provavel"] == semente["tipo_provavel"] \
            and _no_titulo(a) & _no_titulo(semente):
        return True
    pa = _palavras(a["titulo"])
    for b in grupo["itens"]:
        if abs(_dt(a["publicado_utc"]) - _dt(b["publicado_utc"])) > JANELA:
            continue
        pb = _palavras(b["titulo"])
        if pa and pb and len(pa & pb) / len(pa | pb) >= 0.5:
            return True
    return False


def importancia(grupo):
    texto = " ".join(f"{i['titulo']} {i['descricao']}" for i in grupo["itens"])
    tipo = grupo["tipo"]
    n = 2 if tipo in ("lesao", "transacao") else 1
    if tipo in ("lesao", "transacao") and any(a.get("posicao") == "QB" for a in grupo["atletas"]):
        n += 1
    if GRAVE.search(texto):
        n += 1
    fontes = len(grupo["fontes"])
    n += (fontes >= 2) + (fontes >= 3)
    if GRANDE.search(texto):
        n += 1
    if len(grupo["times"]) > 3:  # resumão com vários times (lista, ranking): no máximo 2
        n = min(n, 2)
    if any(a["nome"] in BRASILEIROS for a in grupo["atletas"]) or \
            any(b in texto for b in BRASILEIROS):
        n += 1
    return max(1, min(5, n))


def agrupar(itens):
    """Assuntos, do mais importante (e mais recente) para o menos."""
    grupos = []
    for it in itens:  # itens vêm do mais antigo para o mais novo
        alvo = next((g for g in grupos if _mesmo_assunto(it, g)), None)
        if alvo is None:
            alvo = {"id": it["id"], "itens": []}
            grupos.append(alvo)
        alvo["itens"].append(it)
    for g in grupos:
        its = g["itens"]
        tipos = [i["tipo_provavel"] for i in its]
        g["tipo"] = max(set(tipos), key=lambda t: (tipos.count(t), t != "noticia_geral"))
        # Status mais forte que alguma fonte sustenta (a rotina pode rebaixar, nunca subir).
        g["sinal_status"] = max((i["sinal_status"] for i in its), key=ORDEM_STATUS.get)
        g["fontes"] = sorted({i["fonte"] for i in its})
        g["links"] = [{"fonte": i["fonte"], "link": i["link"], "titulo": i["titulo"]} for i in its]
        g["times"] = list(dict.fromkeys(t for i in its for t in i["times"]))
        vistos, atletas = set(), []
        for i in its:
            for a in i["atletas"]:
                if a["id"] not in vistos:
                    vistos.add(a["id"])
                    atletas.append(a)
        g["atletas"] = atletas
        g["primeira_utc"] = its[0]["publicado_utc"]
        g["ultima_utc"] = its[-1]["publicado_utc"]
        # Título de exibição: o da fonte mais recente (costuma ser o mais completo).
        g["titulo_original"] = its[-1]["titulo"]
        g["descricao_original"] = next((i["descricao"] for i in reversed(its) if i["descricao"]), "")
        g["importancia"] = importancia(g)
    return sorted(grupos, key=lambda g: (g["importancia"], g["ultima_utc"]), reverse=True)


def assunto(id_assunto, dias=14):
    """Acha um assunto pelo id (usado pela checagem e pelo site)."""
    for g in agrupar(carregar(dias)):
        if g["id"] == id_assunto or any(i["id"] == id_assunto for i in g["itens"]):
            return g
    return None


def recentes(dias=3, agora=None):
    """Assuntos com notícia nos últimos `dias` dias. O agrupamento usa sempre os 14 dias
    guardados, para o id de um assunto não mudar quando a notícia mais antiga sai da janela."""
    agora = agora or datetime.now(timezone.utc)
    corte = agora - timedelta(days=dias)
    return [g for g in agrupar(carregar(14, agora)) if _dt(g["ultima_utc"]) >= corte]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int, default=3)
    a = ap.parse_args()
    grupos = recentes(a.dias)
    print(f"{len(grupos)} assuntos nos últimos {a.dias} dias")
    for g in grupos[:40]:
        print(f"  [{g['importancia']}] {g['id']}  {g['tipo']:<13} {g['sinal_status']:<10} "
              f"{','.join(g['times']) or '-':<10} {len(g['itens'])}x  {g['titulo_original'][:80]}")


if __name__ == "__main__":
    main()
