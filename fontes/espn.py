"""Fonte: endpoints públicos da ESPN (sem chave).

Tudo que fala com a ESPN fica neste arquivo. Se a ESPN mudar ou cair,
só este módulo precisa ser trocado: o resto do projeto lê o formato
"normalizado" que as funções `normalizar_*` devolvem.
"""
import json
import time
import urllib.request

BASE = "https://site.api.espn.com/apis"
# Lição do projeto anterior: sem User-Agent de navegador a ESPN recusa.
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# Quantos jogadores guardar por categoria (a ESPN já ordena do melhor para o pior).
LIMITES = {"passing": 9, "rushing": 3, "receiving": 4, "defensive": 6,
           "interceptions": 9, "kicking": 9}
CATEGORIAS = {"passing": "passe", "rushing": "corrida", "receiving": "recepcao",
              "defensive": "defesa", "interceptions": "interceptacoes",
              "kicking": "chutes"}
STATS_TIME = ["firstDowns", "totalYards", "netPassingYards", "rushingYards",
              "turnovers", "possessionTime", "thirdDownEff"]


def _get(url, tentativas=3):
    ultimo_erro = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                                       "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # rede instável: espera e tenta de novo
            ultimo_erro = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Falha ao buscar {url}: {ultimo_erro}")


# ---------- busca (fala com a internet) ----------

def buscar_placar(semana=None, tipo=None):
    url = f"{BASE}/site/v2/sports/football/nfl/scoreboard"
    if semana:
        url += f"?seasontype={tipo or 2}&week={semana}"
    return _get(url)


def buscar_jogo(evento_id):
    return _get(f"{BASE}/site/v2/sports/football/nfl/summary?event={evento_id}")


def buscar_classificacao():
    return _get(f"{BASE}/v2/sports/football/nfl/standings?level=3")


# ---------- normalização (transforma no formato do Endzone) ----------

def _int(v, padrao=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return padrao


def normalizar_placar(sb):
    """Lista de jogos da semana (com horário, mesmo os que não terminaram)."""
    return {
        "temporada": sb["season"]["year"],
        "tipo_temporada": sb["season"]["type"],
        "semana": sb["week"]["number"],
        "folga": [t["abbreviation"] for t in sb["week"].get("teamsOnBye") or []],
        "jogos": [
            {"id": e["id"], "data_utc": e["date"],
             "status": e["status"]["type"]["name"],
             "finalizado": bool(e["status"]["type"].get("completed")),
             **_lados_placar(e)}
            for e in sb.get("events", [])
        ],
    }


def _lados_placar(evento):
    lados = {}
    for c in (evento.get("competitions") or [{}])[0].get("competitors") or []:
        t = c.get("team") or {}
        lados["casa" if c.get("homeAway") == "home" else "visitante"] = {
            "abrev": t.get("abbreviation"),
            "nome_curto": t.get("shortDisplayName") or t.get("name"),
            "logo": t.get("logo") or f"https://a.espncdn.com/i/teamlogos/nfl/500/"
                                     f"{(t.get('abbreviation') or '').lower()}.png",
            "placar": _int(c.get("score")),
        }
    return lados


def _time(c):
    t = c["team"]
    recordes = {r.get("type"): r.get("summary") for r in c.get("record") or []}
    return {
        "id": t["id"],
        "abrev": t["abbreviation"],
        "nome": t.get("displayName"),
        "nome_curto": t.get("shortDisplayName") or t.get("name"),
        "cor": "#" + (t.get("color") or "333333"),
        "cor_alt": "#" + (t.get("alternateColor") or "999999"),
        "logo": ((t.get("logos") or [{}])[0] or {}).get("href"),
        "placar": _int(c.get("score")),
        "vencedor": bool(c.get("winner")),
        "parciais": [_int(l.get("displayValue")) for l in c.get("linescores") or []],
        "recorde": recordes.get("total"),
    }


def normalizar_jogo(s):
    comp = s["header"]["competitions"][0]
    times = {c["homeAway"]: _time(c) for c in comp["competitors"]}
    abrev_por_id = {t["id"]: t["abrev"] for t in times.values()}

    pontuacoes = [
        {"quarto": p["period"]["number"],
         "relogio": p["clock"]["displayValue"],
         "time": abrev_por_id.get((p.get("team") or {}).get("id")),
         "tipo": (p.get("scoringType") or {}).get("abbreviation"),
         "texto": p.get("text"),
         "placar_casa": _int(p.get("homeScore")),
         "placar_visitante": _int(p.get("awayScore"))}
        for p in s.get("scoringPlays") or []
    ]

    jogadores = {}
    for bloco in (s.get("boxscore") or {}).get("players") or []:
        abrev = bloco["team"]["abbreviation"]
        jogadores[abrev] = {}
        for cat in bloco.get("statistics") or []:
            if cat["name"] not in LIMITES:
                continue
            jogadores[abrev][CATEGORIAS[cat["name"]]] = [
                {"id": str(a["athlete"].get("id") or ""),
                 "nome": a["athlete"]["displayName"],
                 "camisa": a["athlete"].get("jersey"),
                 "stats": dict(zip(cat["labels"], a["stats"]))}
                for a in cat["athletes"][:LIMITES[cat["name"]]]
            ]

    est_time = {}
    for t in (s.get("boxscore") or {}).get("teams") or []:
        est_time[abrev_por_id.get(t["team"]["id"])] = {
            x["name"]: x["displayValue"] for x in t.get("statistics") or []
            if x["name"] in STATS_TIME}

    gi = s.get("gameInfo") or {}
    venue = gi.get("venue") or {}
    return {
        "id": comp["id"],
        "fonte": "ESPN",
        "temporada": s["header"]["season"]["year"],
        "tipo_temporada": s["header"]["season"]["type"],
        "semana": s["header"].get("week"),
        "data_utc": comp["date"],
        "status": comp["status"]["type"]["name"],
        "finalizado": bool(comp["status"]["type"].get("completed")),
        "detalhe": comp["status"]["type"].get("detail"),
        "campo_neutro": bool(comp.get("neutralSite")),
        "local": {"estadio": venue.get("fullName"),
                  "cidade": (venue.get("address") or {}).get("city"),
                  "estado": (venue.get("address") or {}).get("state"),
                  "publico": gi.get("attendance")},
        "casa": times["home"],
        "visitante": times["away"],
        "pontuacoes": pontuacoes,
        "jogadores": jogadores,
        "estatisticas_time": est_time,
    }


def normalizar_classificacao(st):
    """Classificação por conferência e divisão."""
    nomes = ["wins", "losses", "ties", "winPercent", "playoffSeed", "clincher",
             "pointsFor", "pointsAgainst", "differential", "streak"]
    saida = {}
    for conf in st.get("children") or []:
        saida[conf["abbreviation"] if "abbreviation" in conf else conf["name"]] = {
            div["name"]: [
                {"abrev": e["team"]["abbreviation"],
                 "nome": e["team"].get("displayName"),
                 **{s["name"]: s.get("displayValue") for s in e.get("stats") or []
                    if s["name"] in nomes}}
                for e in (div.get("standings") or {}).get("entries") or []
            ]
            for div in conf.get("children") or []
        }
    return saida


# ---------- times: elenco, calendário e líderes ----------

def buscar_times():
    d = _get(f"{BASE}/site/v2/sports/football/nfl/teams")
    return [t["team"] for t in d["sports"][0]["leagues"][0]["teams"]]


def buscar_elenco(time_id):
    return _get(f"{BASE}/site/v2/sports/football/nfl/teams/{time_id}/roster")


def buscar_calendario(time_id):
    return _get(f"{BASE}/site/v2/sports/football/nfl/teams/{time_id}/schedule")


def buscar_lideres(time_id, temporada, tipo=2):
    return _get("https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/"
                f"seasons/{temporada}/types/{tipo}/teams/{time_id}/leaders")


GRUPOS = {"offense": "ataque", "defense": "defesa", "specialTeam": "especiais",
          "injuredReserveOrOut": "lesionados"}  # practice squad e suspensos ficam de fora
LIDERES = [("passingLeader", "Passe"), ("rushingLeader", "Corrida"),
           ("receivingLeader", "Recepção"), ("totalTackles", "Tackles"),
           ("sacks", "Sacks"), ("interceptions", "Interceptações")]
TRADUZ = [("YDS", "jardas"), ("CAR", "corridas"), ("REC", "recepções")]


def _atleta(a):
    lesoes = a.get("injuries") or []
    return {
        "id": str(a.get("id")),
        "nome": a.get("fullName") or a.get("displayName"),
        "camisa": a.get("jersey"),
        "posicao": (a.get("position") or {}).get("abbreviation"),
        "idade": a.get("age"),
        "universidade": (a.get("college") or {}).get("name"),
        "experiencia": (a.get("experience") or {}).get("years"),
        "lesao": lesoes[0].get("status") if lesoes else None,
    }


def normalizar_time(t, elenco, calendario, lideres):
    grupos = {v: [] for v in GRUPOS.values()}
    for g in (elenco or {}).get("athletes") or []:
        if g.get("position") in GRUPOS:
            grupos[GRUPOS[g["position"]]] = [_atleta(a) for a in g.get("items") or []]
    por_id = {a["id"]: a for lista in grupos.values() for a in lista}

    jogos = []
    for e in (calendario or {}).get("events") or []:
        comp = (e.get("competitions") or [{}])[0]
        lados = {c.get("homeAway"): c for c in comp.get("competitors") or []}
        meu = next((c for c in lados.values() if c["team"].get("abbreviation") == t["abbreviation"]), None)
        adv = next((c for c in lados.values() if c is not meu), None)
        if not meu or not adv:
            continue
        fim = bool(((comp.get("status") or {}).get("type") or {}).get("completed"))
        pt = _int((meu.get("score") or {}).get("value") if isinstance(meu.get("score"), dict) else meu.get("score"))
        pa = _int((adv.get("score") or {}).get("value") if isinstance(adv.get("score"), dict) else adv.get("score"))
        jogos.append({
            "id": e.get("id"), "semana": (e.get("week") or {}).get("number"),
            "tipo": (e.get("seasonType") or {}).get("type"), "data_utc": e.get("date"),
            "em_casa": meu.get("homeAway") == "home", "adversario": adv["team"].get("abbreviation"),
            "finalizado": fim, "placar_time": pt if fim else None, "placar_adv": pa if fim else None,
            "resultado": ("V" if pt > pa else "D" if pt < pa else "E") if fim else None,
        })

    lid = []
    cats = {c.get("name"): c for c in (lideres or {}).get("categories") or []}
    for chave, rotulo in LIDERES:
        c = cats.get(chave)
        top = ((c or {}).get("leaders") or [None])[0]
        if not top:
            continue
        ref = (top.get("athlete") or {}).get("$ref") or ""
        aid = ref.split("/athletes/")[-1].split("?")[0] if "/athletes/" in ref else ""
        atleta = por_id.get(aid)
        if not atleta:
            continue
        valor = str(top.get("displayValue") or "")
        for de, para in TRADUZ:
            valor = valor.replace(de, para)
        lid.append({"categoria": rotulo, "nome": atleta["nome"], "camisa": atleta["camisa"],
                    "posicao": atleta["posicao"], "valor": valor})

    return {
        "id": t["id"], "abrev": t["abbreviation"], "nome": t.get("displayName"),
        "nome_curto": t.get("shortDisplayName") or t.get("name"),
        "cor": "#" + (t.get("color") or "333333"), "cor_alt": "#" + (t.get("alternateColor") or "999999"),
        "logo": ((t.get("logos") or [{}])[0] or {}).get("href"),
        "elenco": grupos, "calendario": jogos, "lideres": lid, "fonte": "ESPN",
    }
