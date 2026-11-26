"""Checagem automática: todo número de um texto precisa existir nos dados.

Regras:
- Placar escrito como "27 a 24" precisa ser um placar que de fato aconteceu:
  o final OU qualquer placar parcial (após cada pontuação ou ao fim de cada
  quarto). Lição do projeto anterior: não aceitar só o placar final.
- Qualquer outro número precisa aparecer nos dados do jogo (estatísticas,
  recordes, jogadas), ou ser derivado direto deles (diferença de placar,
  soma de pontos, horário do jogo em Brasília, número da semana).
- Jogadores citados em "jogadores" precisam existir nos dados.
"""
import json
import re

from scripts.comum import para_brasilia

TIPOS = {"resumo_jogo", "resumo_semana", "transacao", "lesao", "playoffs", "draft",
         "power_ranking", "jogo_da_semana", "noticia_geral"}
STATUS = {"CONFIRMADO", "REPORTADO", "RUMOR"}
CAMPOS = ["titulo", "subtitulo", "corpo", "tipo", "status", "importancia", "times",
          "jogadores", "fontes", "alertas"]

RE_PLACAR = re.compile(r"\b(\d{1,2})\s+a\s+(\d{1,2})\b")
RE_NUMERO = re.compile(r"\d+(?:[.,]\d+)?")
SEMPRE_OK = {"0", "1", "2", "3", "4"}  # quartos, descidas, contagens pequenas


def _placares(jogo):
    pares = {(jogo["casa"]["placar"], jogo["visitante"]["placar"]), (0, 0)}
    for p in jogo.get("pontuacoes") or []:
        pares.add((p["placar_casa"], p["placar_visitante"]))
    c = v = 0
    for pc, pv in zip(jogo["casa"].get("parciais") or [], jogo["visitante"].get("parciais") or []):
        c, v = c + pc, v + pv
        pares.add((c, v))
    return pares


def _numeros_permitidos(jogo, pares):
    texto = json.dumps(jogo, ensure_ascii=False)
    ok = {n.replace(",", ".") for n in RE_NUMERO.findall(texto)}
    for a, b in pares:
        ok.update({str(abs(a - b)), str(a + b)})
    ok.update({str(jogo.get("semana")), str(jogo.get("temporada"))})
    try:
        h = para_brasilia(jogo["data_utc"])
        ok.update({str(h.hour), f"{h.hour:02d}", f"{h.minute:02d}", str(h.day), str(h.month)})
    except Exception:
        pass
    return ok


def contexto(jogos, extras=None):
    """Junta os números e placares permitidos de um ou mais jogos."""
    pares, nums, nomes = set(), set(SEMPRE_OK), set()
    for j in jogos:
        p = _placares(j)
        pares |= p
        nums |= _numeros_permitidos(j, p)
        for blocos in (j.get("jogadores") or {}).values():
            for lista in blocos.values():
                nomes.update(a["nome"] for a in lista)
        for pt in j.get("pontuacoes") or []:
            nomes.add(pt.get("texto") or "")
    if extras is not None:
        nums.update(n.replace(",", ".") for n in RE_NUMERO.findall(
            json.dumps(extras, ensure_ascii=False)))
    nums.add(str(len(jogos)))
    return {"pares": pares, "nums": nums, "nomes": nomes}


def _textos(item):
    partes = [item.get(k) or "" for k in ("titulo", "subtitulo", "corpo", "por_que_importa")]
    for n in item.get("notas") or []:
        partes.append(str(n.get("motivo") or ""))
    # Nomes de time com número ("49ers") não são estatística.
    return re.sub(r"\b49ers\b", "Niners", "\n".join(partes), flags=re.IGNORECASE)


def verificar(item, ctx):
    """Devolve a lista de problemas (vazia = tudo certo)."""
    probs = []
    for c in CAMPOS:
        if c not in item:
            probs.append(f"campo obrigatório ausente: {c}")
    if item.get("tipo") not in TIPOS:
        probs.append(f"tipo inválido: {item.get('tipo')}")
    if item.get("status") not in STATUS:
        probs.append(f"status inválido: {item.get('status')}")
    if not isinstance(item.get("importancia"), int) or not 1 <= item["importancia"] <= 5:
        probs.append("importancia precisa ser um inteiro de 1 a 5")
    for n in item.get("notas") or []:
        if not isinstance(n.get("nota"), (int, float)) or not 0 <= n["nota"] <= 10:
            probs.append(f"nota fora de 0 a 10: {n}")

    texto = _textos(item)
    usados = set()
    for m in RE_PLACAR.finditer(texto):
        a, b = int(m.group(1)), int(m.group(2))
        if (a, b) not in ctx["pares"] and (b, a) not in ctx["pares"]:
            probs.append(f'placar "{m.group(0)}" não aparece nos dados (nem como parcial)')
        usados.update({m.start(1), m.start(2)})
    for m in RE_NUMERO.finditer(texto):
        if m.start() in usados:
            continue
        n = m.group(0).replace(",", ".")
        if n not in ctx["nums"]:
            trecho = texto[max(0, m.start() - 25): m.end() + 25].replace("\n", " ")
            probs.append(f'número {m.group(0)} não encontrado nos dados: "...{trecho}..."')

    for nome in item.get("jogadores") or []:
        if not any(nome in n for n in ctx["nomes"]):
            probs.append(f"jogador citado não aparece nos dados: {nome}")
    return probs
