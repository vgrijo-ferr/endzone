"""Análises da rodada, calculadas SÓ a partir dos dados coletados (sem IA).

- Índice Endzone (IE): uma nota de impacto por jogador, com fórmula fixa e pública.
- Decisivos: os maiores IE da rodada.
- Líderes da rodada: maiores números em cada estatística.
- Jogos épicos: prorrogação, virada no 4º quarto, decisão por 3 pontos ou menos,
  ou placar decidido nos 2 minutos finais.
"""


def _n(v):
    """'2-15' -> 2 ; '21/27' -> 21 ; '7.2' -> 7.2 ; '--' -> 0"""
    try:
        s = str(v).split("/")[0].split("-")[0] if str(v)[:1] != "-" else str(v)
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def _par(v):
    """'21/27' -> (21, 27)"""
    try:
        a, b = str(v).split("/")
        return int(a), int(b)
    except ValueError:
        return 0, 0


FORMULA = ("Índice Endzone (IE) = jardas de passe ÷ 25 + 4 por TD lançado − 2 por INT; "
           "jardas corridas ou recebidas ÷ 10 + 6 por TD + 0,5 por recepção; "
           "defesa: 0,5 por tackle + 3 por sack + 1 por tackle para perda + 1 por passe desviado "
           "+ 5 por interceptação + 6 por TD defensivo; chutador: 2 por field goal convertido − 1 por erro.")


def jogadores_do_jogo(jogo):
    """Junta as categorias de cada jogador e calcula o IE."""
    por = {}
    for abrev, blocos in (jogo.get("jogadores") or {}).items():
        lado = "casa" if jogo["casa"]["abrev"] == abrev else "visitante"
        time = jogo[lado]
        for cat, lista in blocos.items():
            for a in lista:
                p = por.setdefault((a["nome"], abrev), {
                    "nome": a["nome"], "camisa": a.get("camisa"), "abrev": abrev, "id": a.get("id"),
                    "time": time.get("nome_curto"), "cor": time.get("cor"), "cor_alt": time.get("cor_alt"),
                    "jogo_id": jogo["id"], "cats": {}, "ie": 0.0})
                p["cats"][cat] = a["stats"]
    for p in por.values():
        c, ie = p["cats"], 0.0
        if "passe" in c:
            s = c["passe"]
            ie += _n(s.get("YDS")) / 25 + 4 * _n(s.get("TD")) - 2 * _n(s.get("INT"))
        if "corrida" in c:
            s = c["corrida"]
            ie += _n(s.get("YDS")) / 10 + 6 * _n(s.get("TD"))
        if "recepcao" in c:
            s = c["recepcao"]
            ie += _n(s.get("YDS")) / 10 + 6 * _n(s.get("TD")) + 0.5 * _n(s.get("REC"))
        if "defesa" in c:
            s = c["defesa"]
            ie += (0.5 * _n(s.get("TOT")) + 3 * _n(s.get("SACKS")) + _n(s.get("TFL"))
                   + _n(s.get("PD")) + 6 * _n(s.get("TD")))
        if "interceptacoes" in c:
            s = c["interceptacoes"]
            ie += 5 * _n(s.get("INT")) + 6 * _n(s.get("TD"))
        if "chutes" in c:
            feitos, tentados = _par(c["chutes"].get("FG"))
            ie += 2 * feitos - (tentados - feitos)
        p["ie"] = round(ie, 1)
        p["linha"] = linha_stats(c)
    return list(por.values())


def linha_stats(c):
    """Até 4 números principais, para o card do jogador."""
    if "passe" in c:
        s = c["passe"]
        return [(s.get("YDS"), "JDS"), (s.get("TD"), "TD"), (s.get("INT"), "INT"), (s.get("C/ATT"), "C/T")]
    if "corrida" in c and _n(c["corrida"].get("YDS")) >= _n((c.get("recepcao") or {}).get("YDS")):
        s = c["corrida"]
        return [(s.get("YDS"), "JDS"), (s.get("TD"), "TD"), (s.get("CAR"), "CORR"), (s.get("LONG"), "MAIOR")]
    if "recepcao" in c:
        s = c["recepcao"]
        return [(s.get("YDS"), "JDS"), (s.get("TD"), "TD"), (s.get("REC"), "REC"), (s.get("LONG"), "MAIOR")]
    if "chutes" in c and not ("defesa" in c):
        s = c["chutes"]
        return [(s.get("FG"), "FG"), (s.get("LONG"), "MAIOR"), (s.get("PTS"), "PTS")]
    s = c.get("defesa") or {}
    linha = [(s.get("TOT"), "TACKLES"), (s.get("SACKS"), "SACKS"), (s.get("TFL"), "TFL")]
    if "interceptacoes" in c:
        linha.append((c["interceptacoes"].get("INT"), "INT"))
    return linha


def decisivos(jogos, n=6):
    todos = [p for j in jogos for p in jogadores_do_jogo(j)]
    return sorted(todos, key=lambda p: -p["ie"])[:n]


def destaque_do_jogo(jogo):
    ps = jogadores_do_jogo(jogo)
    return max(ps, key=lambda p: p["ie"]) if ps else None


CATS_LIDERES = [
    ("Jardas de passe", "passe", "YDS"), ("Jardas corridas", "corrida", "YDS"),
    ("Jardas recebidas", "recepcao", "YDS"), ("Sacks", "defesa", "SACKS"),
    ("Interceptações", "interceptacoes", "INT"), ("Tackles", "defesa", "TOT"),
]


def lideres(jogos):
    todos = [p for j in jogos for p in jogadores_do_jogo(j)]
    saida = []
    for rotulo, cat, chave in CATS_LIDERES:
        cands = [p for p in todos if cat in p["cats"] and _n(p["cats"][cat].get(chave)) > 0]
        if not cands:
            continue
        top = max(cands, key=lambda p: _n(p["cats"][cat].get(chave)))
        if chave in ("SACKS", "INT") and _n(top["cats"][cat].get(chave)) < 2:
            continue  # 1 sack ou 1 interceptação não faz um líder
        saida.append({"rotulo": rotulo, "valor": top["cats"][cat].get(chave), "p": top})
    # TDs de jogada (corrida + recepção)
    tds = [(p, _n((p["cats"].get("corrida") or {}).get("TD")) + _n((p["cats"].get("recepcao") or {}).get("TD")))
           for p in todos]
    tds = [x for x in tds if x[1] > 0]
    if tds:
        p, v = max(tds, key=lambda x: x[1])
        saida.append({"rotulo": "Touchdowns (corrida + recepção)", "valor": int(v), "p": p})
    return saida


def epico(jogo):
    """Selos de emoção, todos tirados do placar e das pontuações."""
    if not jogo.get("finalizado"):
        return []
    casa, vis = jogo["casa"], jogo["visitante"]
    selos = []
    if len(casa.get("parciais") or []) > 4 or "OT" in (jogo.get("detalhe") or "").upper():
        selos.append("Prorrogação")
    venc_casa = casa["placar"] > vis["placar"]
    pts = jogo.get("pontuacoes") or []
    perdendo_no_4 = any(p["quarto"] >= 4 and ((p["placar_casa"] < p["placar_visitante"]) if venc_casa
                                              else (p["placar_visitante"] < p["placar_casa"])) for p in pts)
    if perdendo_no_4 and casa["placar"] != vis["placar"]:
        selos.append("Virada no 4º quarto")
    if abs(casa["placar"] - vis["placar"]) <= 3:
        selos.append("No detalhe")
    if pts and casa["placar"] != vis["placar"]:
        ult = pts[-1]
        mm, _, ss = (ult.get("relogio") or "9:99").partition(":")
        try:
            fim = ult["quarto"] >= 4 and int(mm) * 60 + int(ss or 0) <= 120
        except ValueError:
            fim = False
        antes = pts[-2] if len(pts) > 1 else {"placar_casa": 0, "placar_visitante": 0}
        v_antes = antes["placar_casa"] if venc_casa else antes["placar_visitante"]
        p_antes = antes["placar_visitante"] if venc_casa else antes["placar_casa"]
        # a última pontuação, do vencedor, nos 2 minutos finais, tirou o time do empate ou da derrota
        if fim and v_antes <= p_antes:
            selos.append("Decidido no fim")
    return selos


def semana_foco(semanas):
    """A rodada que o hub analisa: a mais recente com pelo menos 6 jogos encerrados;
    se nenhuma tiver, a mais recente com algum jogo encerrado."""
    for s in semanas:  # semanas vêm da mais nova para a mais antiga
        if sum(1 for j in s["jogos"] if j["finalizado"]) >= 6:
            return s
    return next((s for s in semanas if any(j["finalizado"] for j in s["jogos"])), None)
