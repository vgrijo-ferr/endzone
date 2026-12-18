"""Gera o site estático em _site/ a partir de content/ e data/raw/.

Uso: python scripts/build_site.py
Depois abra _site/index.html no navegador para ver o resultado.

Rede de segurança: antes de publicar, cada texto passa de novo pela
checagem de números. Se falhar, ele NÃO entra no site (e o log avisa).
"""
import html
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jinja2 import Environment, FileSystemLoader, select_autoescape  # noqa: E402

from scripts.comum import (CONTENT, FUSO, RAIZ, RAW, chave_semana, ler_json,  # noqa: E402
                           para_brasilia)
from scripts import analise  # noqa: E402
from scripts import noticias as triagem  # noqa: E402
from scripts.finalizar import contexto_para  # noqa: E402
from scripts.verificacao import verificar  # noqa: E402

SAIDA = RAIZ / "_site"
SITE = RAIZ / "site"
DIAS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
TIPO_PONTO = {"TD": "Touchdown", "FG": "Field goal", "SF": "Safety", "XP": "Ponto extra",
              "D2P": "Conversão de 2", "2PT": "Conversão de 2"}
CATS = [("passe", "Passe"), ("corrida", "Corrida"), ("recepcao", "Recepção"),
        ("defesa", "Defesa"), ("interceptacoes", "Interceptações"), ("chutes", "Chutes")]
ROTULOS = {"C/ATT": "C/T", "YDS": "Jds", "AVG": "Méd", "TD": "TD", "INT": "INT",
           "SACKS": "Sacks", "QBR": "QBR", "RTG": "Rating", "CAR": "Corr", "LONG": "Maior",
           "REC": "Rec", "TGTS": "Alvos", "TOT": "Tackles", "SOLO": "Solo", "TFL": "TFL",
           "PD": "PD", "QB HTS": "Hits QB", "FG": "FG", "PCT": "%", "XP": "XP", "PTS": "Pts"}
STATS_TIME = [("totalYards", "Jardas totais"), ("netPassingYards", "Jardas de passe"),
              ("rushingYards", "Jardas corridas"), ("firstDowns", "First downs"),
              ("thirdDownEff", "3ª descida"), ("turnovers", "Turnovers"),
              ("possessionTime", "Posse de bola")]


# ---------- formatação ----------

def quando(iso):
    d = para_brasilia(iso)
    return f"{DIAS[d.weekday()]}, {d:%d/%m} · {d.hour}h{d:%M}"


def status_pt(jogo):
    det = (jogo.get("detalhe") or "").upper()
    if jogo.get("finalizado"):
        return "Encerrado (prorrogação)" if "OT" in det else "Encerrado"
    return "Ao vivo" if jogo.get("status") == "STATUS_IN_PROGRESS" else "Agendado"


def corpo_html(texto):
    """Markdown mínimo: parágrafos, **negrito** e listas com '- '."""
    blocos = []
    for bloco in re.split(r"\n\s*\n", (texto or "").strip()):
        linhas = [l.strip() for l in bloco.splitlines() if l.strip()]
        esc = [re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(l)) for l in linhas]
        if esc and all(l.startswith("- ") for l in linhas):
            blocos.append("<ul>" + "".join(f"<li>{l[2:]}</li>" for l in esc) + "</ul>")
        else:
            blocos.append("<p>" + "<br>".join(esc) + "</p>")
    return "\n".join(blocos)


FOTO_ESPN = "https://a.espncdn.com/combiner/i?img=/i/headshots/nfl/players/full/{id}.png&w=350&h=254"
IDS_ATLETAS = {}  # (sigla, nome) -> id e nome -> id, montado a partir dos elencos coletados


def id_do_atleta(nome, abrev=None, atleta_id=None):
    if atleta_id:
        return str(atleta_id)
    return IDS_ATLETAS.get((abrev, nome)) or IDS_ATLETAS.get(nome)


def retrato(camisa, cor, cor_alt, atleta_id=None, estilo="circulo"):
    """Foto do jogador (ESPN). Por baixo fica o retrato padrão: se a foto não
    carregar, ele aparece no lugar (silhueta + número da camisa nas cores do time)."""
    n = html.escape(str(camisa or ""))
    cor, cor_alt = cor or "#333333", cor_alt or "#ffffff"
    svg = (
        f'<svg viewBox="0 0 64 64" aria-hidden="true">'
        f'<circle cx="32" cy="32" r="30" fill="{cor}" stroke="{cor_alt}" stroke-width="3"/>'
        f'<circle cx="32" cy="22" r="10" fill="rgba(255,255,255,.22)"/>'
        f'<path d="M13 58c2-13 10-21 19-21s17 8 19 21" fill="rgba(255,255,255,.22)"/>'
        f'<text x="32" y="55" text-anchor="middle" font-size="14" font-weight="800" '
        f'fill="{cor_alt}" stroke="rgba(0,0,0,.35)" stroke-width=".6" '
        f'font-family="Anton,Impact,system-ui,sans-serif">{n}</text></svg>')
    img = ""
    if atleta_id:
        url = html.escape(FOTO_ESPN.format(id=atleta_id))
        img = (f'<img src="{url}" alt="" loading="lazy" decoding="async" '
               f'onload="this.parentNode.classList.add(\'ok\')" onerror="this.remove()">')
        if n:
            img += f'<b class="foto-num">{n}</b>'
    return (f'<span class="retrato foto {estilo}" style="--cor:{cor};--alt:{cor_alt}" '
            f'role="img" aria-label="Camisa {n}">{svg}{img}</span>')


def logo_escuro(url):
    return (url or "").replace("/teamlogos/nfl/500/", "/teamlogos/nfl/500-dark/")


# ---------- notícias ----------

TIPO_NOTICIA = {"lesao": "Lesão", "transacao": "Transação", "noticia_geral": "Geral"}
DIAS_FEED = 7          # o feed mostra assuntos com notícia nos últimos 7 dias
MAX_FEED = 80
IMPORTANCIA_INGLES = 2  # assunto ainda sem texto só aparece (em inglês) a partir desta importância


def quando_curto(iso):
    d = para_brasilia(iso)
    return f"{DIAS[d.weekday()]}, {d:%d/%m} · {d.hour}h{d:%M}"


def montar_noticias(times):
    """Cards do feed: textos do Endzone (português) e, enquanto a rotina não escreve,
    o título original em inglês com o link da fonte."""
    cards = []
    for g in triagem.recentes(DIAS_FEED):
        texto = carregar_texto("noticias", g["id"]) \
            if (CONTENT / "noticias" / f"{g['id']}.json").exists() else None
        if not texto and g["importancia"] < IMPORTANCIA_INGLES:
            continue
        abrevs = (texto or {}).get("times") or g["times"]
        cards.append({
            "id": g["id"], "em_ingles": not texto,
            "titulo": texto["titulo"] if texto else g["titulo_original"],
            "subtitulo": (texto or {}).get("subtitulo") or "",
            "corpo_html": (texto or {}).get("corpo_html") or "",
            "descricao": "" if texto else g["descricao_original"],
            "por_que_importa": (texto or {}).get("por_que_importa") or "",
            "tipo": (texto or {}).get("tipo") or g["tipo"],
            "tipo_pt": TIPO_NOTICIA.get((texto or {}).get("tipo") or g["tipo"], "Geral"),
            "status": (texto or {}).get("status") or g["sinal_status"],
            "importancia": (texto or {}).get("importancia") or g["importancia"],
            "times": [times[a] for a in abrevs if a in times][:4],
            "abrevs": " ".join(abrevs),
            "links": list({l["fonte"]: l for l in reversed(g["links"])}.values()),
            "ultima_utc": g["ultima_utc"], "quando": quando_curto(g["ultima_utc"]),
            "href": f"noticias.html#n-{g['id']}",
        })
    cards.sort(key=lambda c: c["ultima_utc"], reverse=True)
    return cards[:MAX_FEED]


def slides_de_noticias(cards, times, horas=48, maximo=2):
    """1 ou 2 notícias escritas e importantes das últimas 48 h para o carrossel."""
    from datetime import timedelta, timezone
    corte = (datetime.now(timezone.utc) - timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%MZ")
    boas = [c for c in cards if not c["em_ingles"] and c["importancia"] >= 3
            and c["ultima_utc"] >= corte]
    boas.sort(key=lambda c: (c["importancia"], c["ultima_utc"]), reverse=True)
    slides = []
    for c in boas[:maximo]:
        t1 = c["times"][0] if c["times"] else {}
        t2 = c["times"][1] if len(c["times"]) > 1 else t1
        slides.append({"kicker": f"Notícia · {c['tipo_pt']}", "titulo": c["titulo"],
                       "sub": c["subtitulo"], "href": c["href"], "jogo": None,
                       "cor1": t1.get("cor") or "#013369", "cor2": t2.get("cor") or "#d50a0a",
                       "status": c["status"], "noticia": c})
    return slides


# ---------- dados ----------

def carregar_semanas():
    semanas = []
    for arq in RAW.glob("*/*/semana.json"):
        s = ler_json(arq)
        s["chave"] = chave_semana(s["temporada"], s["tipo_temporada"], s["semana"])
        s["nome"] = (f"Semana {s['semana']}" if s["tipo_temporada"] == 2
                     else f"Playoffs · rodada {s['semana']}")
        s["pasta"] = arq.parent
        semanas.append(s)
    return sorted(semanas, key=lambda s: (s["temporada"], s["tipo_temporada"], s["semana"]),
                  reverse=True)


def carregar_texto(secao, ref):
    arq = CONTENT / secao / f"{ref}.json"
    item = ler_json(arq)
    if not item:
        return None
    ctx, erro = contexto_para(secao, ref)
    probs = [erro] if erro else verificar(item, ctx)
    if probs or item.get("alertas"):
        print(f"! {secao}/{ref} fora do site: {(probs or item['alertas'])[:3]}")
        return None
    item["corpo_html"] = corpo_html(item.get("corpo"))
    return item


def montar_jogo(jogo, texto):
    for lado in ("casa", "visitante"):
        jogo[lado]["logo_escuro"] = logo_escuro(jogo[lado].get("logo"))
    cores = {jogo[l]["abrev"]: (jogo[l]["cor"], jogo[l]["cor_alt"]) for l in ("casa", "visitante")}
    camisas = {}
    for abrev, blocos in (jogo.get("jogadores") or {}).items():
        for lista in blocos.values():
            for a in lista:
                camisas.setdefault(a["nome"], (a.get("camisa"), abrev, a.get("id")))
    if texto:
        for n in texto.get("notas") or []:
            camisa, abrev, aid = camisas.get(n.get("jogador"), ("", n.get("time"), None))
            cor, alt = cores.get(abrev or n.get("time"), ("#333333", "#ffffff"))
            n["retrato"] = retrato(camisa, cor, alt, id_do_atleta(n.get("jogador"), abrev, aid))
    jogo["quando"] = quando(jogo["data_utc"])
    jogo["status_pt"] = status_pt(jogo)
    for p in jogo.get("pontuacoes") or []:
        p["tipo_pt"] = TIPO_PONTO.get(p.get("tipo"), p.get("tipo") or "")
    return jogo


# ---------- times e classificação ----------

def logo_padrao(abrev):
    return f"https://a.espncdn.com/i/teamlogos/nfl/500/{abrev.lower()}.png"


def mapa_times(semanas, jogos):
    """abrev -> dados do time (nome curto, escudo, cores), juntando tudo que foi coletado."""
    times = {}
    for s in semanas:
        for ag in s["jogos"]:
            for lado in ("casa", "visitante"):
                t = ag.get(lado) or {}
                if t.get("abrev"):
                    times.setdefault(t["abrev"], {"abrev": t["abrev"], "nome_curto": t.get("nome_curto"),
                                                  "logo": t.get("logo")})
    for j in jogos:
        for lado in ("casa", "visitante"):
            t = j[lado]
            d = times.setdefault(t["abrev"], {"abrev": t["abrev"]})
            d.update({"nome": t.get("nome"), "nome_curto": t.get("nome_curto"),
                      "cor": t.get("cor"), "cor_alt": t.get("cor_alt"), "logo": t.get("logo")})
    for d in times.values():
        d.setdefault("logo", logo_padrao(d["abrev"]))
        d["logo"] = d["logo"] or logo_padrao(d["abrev"])
        d["logo_escuro"] = logo_escuro(d["logo"])
        d.setdefault("cor", "#333333")
        d.setdefault("cor_alt", "#ffffff")
    return times


CLINCHER = {"z": "Garantiu a divisão", "y": "Garantiu a divisão", "x": "Garantiu vaga",
            "*": "Garantiu a folga na 1ª rodada", "e": "Eliminado"}


def montar_classificacao(times):
    from scripts.comum import RAW
    arqs = sorted(RAW.glob("*/classificacao.json"))
    if not arqs:
        return None
    dados = ler_json(arqs[-1])
    confs = []
    for conf, divisoes in dados.items():
        todos = []
        divs = []
        for nome_div, linhas in divisoes.items():
            linhas_fmt = []
            for l in sorted(linhas, key=lambda x: -float(x.get("winPercent") or 0)):
                t = times.get(l["abrev"]) or {"abrev": l["abrev"], "nome_curto": l.get("nome"),
                                              "logo": logo_padrao(l["abrev"]),
                                              "logo_escuro": logo_escuro(logo_padrao(l["abrev"]))}
                seq = (l.get("streak") or "").replace("W", "V").replace("L", "D").replace("T", "E")
                item = {**l, "time": t, "seq": seq,
                        "clinch": CLINCHER.get((l.get("clincher") or "").strip()),
                        "seed": int(l["playoffSeed"]) if str(l.get("playoffSeed") or "").isdigit() else 99}
                linhas_fmt.append(item)
                todos.append(item)
            divs.append({"nome": nome_div.replace(conf + " ", ""), "linhas": linhas_fmt})
        todos.sort(key=lambda x: x["seed"])
        confs.append({"nome": conf, "divisoes": divs,
                      "dentro": [x for x in todos if x["seed"] <= 7],
                      "fora": [x for x in todos if x["seed"] > 7]})
    return confs


def semana_atual(semanas):
    """A rodada em andamento: a mais antiga que ainda tem jogo por acontecer."""
    pendentes = [s for s in semanas if any(not j["finalizado"] for j in s["jogos"])]
    return pendentes[-1] if pendentes else (semanas[0] if semanas else None)


DIAS_LONGOS = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"]


def agenda_por_dia(s):
    dias = {}
    for c in sorted(s["cards"], key=lambda c: c["agenda"]["data_utc"]):
        d = para_brasilia(c["agenda"]["data_utc"])
        chave = d.date()
        dias.setdefault(chave, {"titulo": f"{DIAS_LONGOS[d.weekday()]}, {d:%d/%m}", "jogos": []})
        c["hora"] = f"{d.hour}h{d:%M}"
        dias[chave]["jogos"].append(c)
    return [dias[k] for k in sorted(dias)]


def carregar_times():
    anos = sorted(RAW.glob("*/times"))
    if not anos:
        return {}
    return {p.stem: ler_json(p) for p in sorted(anos[-1].glob("*.json"))}


def posicao_na_divisao(confs, abrev):
    for conf in confs or []:
        for d in conf["divisoes"]:
            for i, l in enumerate(d["linhas"], 1):
                if l["abrev"] == abrev:
                    return {"conf": conf["nome"], "div": f"{conf['nome']} {d['nome']}", "pos": i, "linha": l}
    return None


LESOES = {"injured reserve": "Lista de lesionados (IR)", "out": "Fora", "questionable": "Dúvida",
          "doubtful": "Improvável", "day-to-day": "Dia a dia", "suspension": "Suspenso",
          "physically unable to perform": "PUP (sem condição física)", "probable": "Provável"}


def lesao_pt(s):
    return LESOES.get((s or "").strip().lower(), s) if s else s


def montar_time(t, confs, ids_com_pagina, textos_por_time, times):
    t["logo_escuro"] = logo_escuro(t.get("logo"))
    t["classif"] = posicao_na_divisao(confs, t["abrev"])
    for j in t.get("calendario") or []:
        d = para_brasilia(j["data_utc"]) if j.get("data_utc") else None
        j["quando"] = quando(j["data_utc"]) if d else ""
        j["adv"] = times.get(j["adversario"]) or {"abrev": j["adversario"], "nome_curto": j["adversario"],
                                                  "logo": logo_padrao(j["adversario"]),
                                                  "logo_escuro": logo_escuro(logo_padrao(j["adversario"]))}
        j["pagina"] = j["id"] in ids_com_pagina
    for l in t.get("lideres") or []:
        l["retrato"] = retrato(l.get("camisa"), t["cor"], t["cor_alt"], id_do_atleta(l["nome"], t["abrev"]))
    for grupo in (t.get("elenco") or {}).values():
        for a in grupo:
            a["retrato"] = retrato(a.get("camisa"), t["cor"], t["cor_alt"], a.get("id"))
            a["lesao"] = lesao_pt(a.get("lesao"))
    t["textos"] = textos_por_time.get(t["abrev"], [])
    return t


def rodada_completa(semanas):
    """Rodadas com todos os jogos encerrados, da mais nova para a mais antiga."""
    return [s for s in semanas if s["jogos"] and all(j["finalizado"] for j in s["jogos"])]


def lesoes_do_elenco(dados_times):
    """Status de lesão de cada atleta, a partir dos elencos coletados (nome -> status em português)."""
    out = {}
    for t in (dados_times or {}).values():
        for grupo in (t.get("elenco") or {}).values():
            for a in grupo:
                if a.get("lesao"):
                    out[a["nome"]] = lesao_pt(a["lesao"])
    return out


def resumo_do_jogo(j, lesoes):
    """Resumo curto, só com dados: placar, destaque, jogo pegado e lesão. Nada de texto escrito."""
    venc = j["casa"] if j["casa"]["vencedor"] else j["visitante"]
    perd = j["visitante"] if venc is j["casa"] else j["casa"]
    partes = []
    p = analise.destaque_do_jogo(j)
    if p:
        stats = [f"{v} {r.lower()}" for v, r in p.get("linha", []) if v not in (None, "", "0")][:2]
        partes.append(f"Destaque: {p['nome']}" + (f" ({', '.join(stats)})" if stats else ""))
    selos = analise.epico(j)
    if selos:
        partes.append("Jogo pegado: " + " · ".join(x.lower() for x in selos[:2]))
    else:
        margem = abs(int(venc["placar"]) - int(perd["placar"]))
        partes.append(f"Vitória por {margem}")
    lesionados = []
    for jog in analise.jogadores_do_jogo(j):
        if jog["nome"] in lesoes:
            lesionados.append(f"{jog['nome']} ({lesoes[jog['nome']].lower()})")
    if lesionados:
        partes.append("Lesão: " + ", ".join(lesionados[:1]))
    return venc, perd, " · ".join(partes)


def slides_da_rodada(s, lesoes):
    """Um slide por jogo da rodada, em ordem de horário. Tudo sai dos dados coletados."""
    slides = []
    jogos = [c for c in s["cards"] if c["jogo"]]
    jogos.sort(key=lambda c: c["agenda"]["data_utc"])
    for c in jogos:
        j = c["jogo"]
        venc, perd, sub = resumo_do_jogo(j, lesoes)
        slides.append({"kicker": f"{s['nome']} · Final", "titulo": f"{venc['nome_curto']} {venc['placar']} × {perd['placar']} {perd['nome_curto']}",
                       "sub": sub, "href": f"jogo/{j['id']}.html", "cor1": venc["cor"], "cor2": perd["cor"],
                       "status": "", "jogo": j})
    return slides


def montar_carrossel(semanas, dados_times=None):
    """O carrossel mostra a última rodada com todos os jogos encerrados. Enquanto a rodada atual
    não termina, continua mostrando a anterior."""
    lesoes = lesoes_do_elenco(dados_times)
    for s in rodada_completa(semanas):
        slides = slides_da_rodada(s, lesoes)
        if slides:
            return slides
    return []


# Duplas clássicas (prioridade 3). Edite aqui para ajustar.
RIVAIS = {frozenset(p) for p in [
    ("GB", "CHI"), ("GB", "MIN"), ("CHI", "DET"), ("DAL", "PHI"), ("DAL", "WSH"), ("NYG", "PHI"),
    ("NYG", "DAL"), ("PIT", "BAL"), ("PIT", "CLE"), ("NE", "NYJ"), ("NE", "BUF"), ("KC", "LV"),
    ("KC", "DEN"), ("SF", "LAR"), ("SF", "SEA"), ("LAR", "SEA"), ("HOU", "TEN"),
]}
PRIO_ROTULOS = {0: "Seu time", 1: "Disputa pela liderança", 2: "Briga por vaga nos playoffs",
                3: "Rivalidade histórica", 4: "Já se enfrentaram na temporada"}


def info_times(confs):
    """Por time: divisão, vitórias e posição de playoffs (seed), a partir da classificação."""
    info = {}
    for conf in confs or []:
        for d in conf["divisoes"]:
            linhas = d["linhas"]
            venc = [int(float(l.get("wins") or 0)) for l in linhas]
            lider = max(venc) if venc else 0
            for l, v in zip(linhas, venc):
                info[l["abrev"]] = {"div": (conf["nome"], d["nome"]), "vitorias": v,
                                    "na_disputa": v >= lider - 1, "seed": l.get("seed", 99)}
    return info


def prioridade_jogo(vis, casa, info, passados):
    """Prioridade do jogo (0 = seu time, decidido no navegador). 1 a 4 aqui; 9 = normal."""
    a, b = info.get(vis, {}), info.get(casa, {})
    if a.get("div") and a.get("div") == b.get("div") and a.get("na_disputa") and b.get("na_disputa"):
        return 1
    if any(7 <= x.get("seed", 99) <= 10 for x in (a, b)):
        return 2
    par = frozenset((vis, casa))
    if par in RIVAIS:
        return 3
    if par in passados:
        return 4
    return 9


def pares_passados(semanas):
    pares = set()
    for s in semanas:
        for c in s["cards"]:
            j = c["jogo"]
            if j and j.get("finalizado"):
                pares.add(frozenset((j["visitante"]["abrev"], j["casa"]["abrev"])))
    return pares


def montar_hub(semanas, atual, times, dados_times, confs, cards_noticias=()):
    foco = analise.semana_foco(semanas)
    if not foco:
        return None
    jogos_foco = [c["jogo"] for c in foco["cards"] if c["jogo"] and c["jogo"].get("finalizado")]

    def com_retrato(p, estilo="recorte"):
        if p:
            p["retrato"] = retrato(p.get("camisa"), p.get("cor") or "#333", p.get("cor_alt") or "#fff",
                                   id_do_atleta(p["nome"], p.get("abrev"), p.get("id")), estilo)
        return p

    # cards de todos os jogos da rodada em foco
    jogos = []
    for c in foco["cards"]:
        j = c["jogo"]
        jogos.append({**c, "selos": analise.epico(j) if j else [],
                      "destaque": com_retrato(analise.destaque_do_jogo(j)) if j and j.get("finalizado") else None})

    epicos = [{"jogo": c["jogo"], "selos": c["selos"],
               "titulo": (c["texto"] or {}).get("titulo") or
               f"{c['jogo']['visitante']['nome_curto']} × {c['jogo']['casa']['nome_curto']}"}
              for c in jogos if c["selos"] and c["jogo"]]
    epicos.sort(key=lambda e: -len(e["selos"]))

    slides = slides_de_noticias(cards_noticias, times) + montar_carrossel(semanas, dados_times)

    com_texto = sorted([c for c in foco["cards"] if c["texto"]],
                       key=lambda c: (-c["texto"].get("importancia", 0), c["agenda"]["data_utc"]))
    em30 = [{"titulo": c["texto"]["titulo"], "href": f"jogo/{c['jogo']['id']}.html"} for c in com_texto[:3]]

    decisivos = [com_retrato(p) for p in analise.decisivos(jogos_foco)]

    # próxima rodada: todos os jogos dela, com prioridade (1 a 4; o seu time vem por cima no navegador)
    proxima = None
    futuros = [(s, c) for s in reversed(semanas) for c in s["cards"] if not c["agenda"]["finalizado"]]
    if futuros:
        futuros.sort(key=lambda x: x[1]["agenda"]["data_utc"])
        sem = futuros[0][0]
        lista = [c for s, c in futuros if s is sem]
        info = info_times(confs)
        passados = pares_passados(semanas)
        itens = []
        for c in lista:
            a = c["agenda"]
            pr = prioridade_jogo(a["visitante"]["abrev"], a["casa"]["abrev"], info, passados)
            itens.append({"quando": c["quando"], "vis": a["visitante"], "casa": a["casa"], "prio": pr,
                          "rotulo": PRIO_ROTULOS.get(pr, ""), "ord": a["data_utc"],
                          "abrevs": f"{a['visitante']['abrev']} {a['casa']['abrev']}"})
        itens.sort(key=lambda x: (x["prio"], x["ord"]))
        proxima = {"nome": sem["nome"], "restantes": len(lista), "jogos": itens}

    # Monte o seu Endzone: resumo de cada time (vai embutido na página)
    resumo_times = {}
    for ab, t in sorted(dados_times.items(), key=lambda x: x[1].get("nome") or x[0]):
        cl = posicao_na_divisao(confs, ab)
        camp = ""
        if cl:
            l = cl["linha"]
            camp = f"{l['wins']}-{l['losses']}" + (f"-{l['ties']}" if l.get("ties") not in ("0", 0, None) else "") \
                   + f" · {cl['pos']}º na {cl['div']}"
        cal = t.get("calendario") or []
        fim = [j for j in cal if j["finalizado"]]
        fut = [j for j in cal if not j["finalizado"]]
        nome_adv = lambda a: (times.get(a) or {}).get("nome_curto") or a
        ult = None
        if fim:
            j = fim[-1]
            ult = {"res": j["resultado"], "href": f"jogo/{j['id']}.html" if j["id"] in {x["id"] for x in jogos_todos_global} else None,
                   "texto": f"{j['resultado']} {j['placar_time']}-{j['placar_adv']} {'vs' if j['em_casa'] else '@'} {nome_adv(j['adversario'])}"}
        prox = None
        if fut:
            j = fut[0]
            prox = {"texto": f"{'vs' if j['em_casa'] else '@'} {nome_adv(j['adversario'])}", "quando": quando(j["data_utc"])}
        resumo_times[ab] = {"nome": t.get("nome"), "logo": logo_escuro(t.get("logo")), "cor": t.get("cor"),
                            "campanha": camp, "ultimo": ult, "proximo": prox}

    return {
        "foco": foco, "slides": slides, "em30": em30,
        "ultimas": cards_noticias[:5],
        "destaque": decisivos[0] if decisivos else None, "proxima": proxima,
        "decisivos": decisivos, "formula": analise.FORMULA, "epicos": epicos[:6],
        "jogos": jogos, "lideres": analise.lideres(jogos_foco),
        "anteriores": [x for x in semanas if x is not foco and x["finalizados"]],
        "times_lista": [{"abrev": ab, "nome": v["nome"]} for ab, v in resumo_times.items()],
        "times_json": json.dumps(resumo_times, ensure_ascii=False).replace("</", "<\\/"),
    }


jogos_todos_global = []


def montar_faixa(semana):
    if not semana:
        return []
    faixa = []
    for c in sorted(semana["cards"], key=lambda c: c["agenda"]["data_utc"]):
        a, j = c["agenda"], c["jogo"]
        vis, casa = (j["visitante"], j["casa"]) if j else (a["visitante"], a["casa"])
        d = para_brasilia(a["data_utc"])
        faixa.append({"vis": vis, "casa": casa, "fim": a["finalizado"],
                      "status": "FINAL" if a["finalizado"] else f"{DIAS[d.weekday()]} {d.hour}h{d:%M}",
                      "href": f"jogo/{j['id']}.html" if j else "agenda.html"})
    return faixa


# ---------- build ----------

def escrever(caminho, html_txt):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(html_txt, encoding="utf-8")


def main():
    env = Environment(loader=FileSystemLoader(SITE / "templates"),
                      autoescape=select_autoescape(["html"]))
    # Versão do CSS no endereço: quando o estilo muda, o navegador baixa o novo em vez de usar o
    # guardado (sem isso, HTML novo com CSS antigo quebra o layout por alguns minutos).
    import hashlib
    versao_css = hashlib.sha1((SITE / "static" / "estilo.css").read_bytes()).hexdigest()[:8]
    env.globals.update(CATS=CATS, ROTULOS=ROTULOS, STATS_TIME=STATS_TIME, versao_css=versao_css,
                       atualizado=datetime.now(FUSO).strftime("%d/%m/%Y às %Hh%M"))
    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    SAIDA.mkdir(parents=True)
    shutil.copytree(SITE / "static", SAIDA / "static")

    dados_times = carregar_times()
    for ab, t in dados_times.items():
        for grupo in (t.get("elenco") or {}).values():
            for a in grupo:
                if a.get("id"):
                    IDS_ATLETAS[(ab, a["nome"])] = a["id"]
                    IDS_ATLETAS.setdefault(a["nome"], a["id"])

    semanas = carregar_semanas()
    jogos_todos = []
    total = 0
    for s in semanas:
        cards = []
        for ag in s["jogos"]:
            jogo = ler_json(s["pasta"] / f"jogo-{ag['id']}.json")
            texto = carregar_texto("jogos", ag["id"]) if jogo else None
            if jogo:
                montar_jogo(jogo, texto)
                jogos_todos.append(jogo)
                escrever(SAIDA / "jogo" / f"{jogo['id']}.html", env.get_template("jogo.html").render(
                    raiz="../", aba="agenda", jogo=jogo, texto=texto, semana=s,
                    titulo=(texto or {}).get("titulo") or
                    f"{jogo['visitante']['nome_curto']} x {jogo['casa']['nome_curto']}"))
                total += 1
            cards.append({"agenda": ag, "jogo": jogo, "texto": texto,
                          "quando": quando(ag["data_utc"]),
                          "ordem": (-(texto or {}).get("importancia", 0), ag["data_utc"])})
        cards.sort(key=lambda c: c["ordem"])
        s["cards"] = cards
        s["resumo"] = carregar_texto("semanas", s["chave"])
        s["finalizados"] = sum(1 for c in cards if c["agenda"]["finalizado"])

    times = mapa_times(semanas, jogos_todos)
    for s in semanas:  # cards de jogos futuros também ganham escudo escuro
        for c in s["cards"]:
            for lado in ("casa", "visitante"):
                t = c["agenda"].get(lado)
                if t and t.get("abrev") in times:
                    t["logo_escuro"] = times[t["abrev"]]["logo_escuro"]
        s["dias"] = agenda_por_dia(s)

    atual = semana_atual(semanas)
    jogos_todos_global[:] = jogos_todos
    env.globals["faixa"] = montar_faixa(atual)
    ordem = list(reversed(semanas))  # da mais antiga para a mais nova
    for i, s in enumerate(ordem):
        s["anterior"] = ordem[i - 1] if i > 0 else None
        s["proxima"] = ordem[i + 1] if i + 1 < len(ordem) else None

    for s in semanas:
        escrever(SAIDA / "semana" / f"{s['chave']}.html", env.get_template("semana.html").render(
            raiz="../", aba="inicio", semana=s, semanas=semanas, titulo=s["nome"], home=False))
        escrever(SAIDA / "agenda" / f"{s['chave']}.html", env.get_template("agenda.html").render(
            raiz="../", aba="agenda", semana=s, atual=atual, titulo=f"Agenda · {s['nome']}"))
    if atual:
        escrever(SAIDA / "agenda.html", env.get_template("agenda.html").render(
            raiz="", aba="agenda", semana=atual, atual=atual, titulo="Agenda"))

    confs = montar_classificacao(times)
    escrever(SAIDA / "classificacao.html", env.get_template("classificacao.html").render(
        raiz="", aba="classificacao", confs=confs, titulo="Classificação"))

    # Times: grade e uma página por time (com elenco, calendário e líderes coletados)
    ids_com_pagina = {j["id"] for j in jogos_todos}
    textos_por_time = {}
    for s in semanas:
        for c in s["cards"]:
            if c["texto"]:
                for ab in c["texto"].get("times") or []:
                    textos_por_time.setdefault(ab, []).append({"titulo": c["texto"]["titulo"],
                                                               "href": f"jogo/{c['jogo']['id']}.html",
                                                               "semana": s["nome"]})
    for ab, t in dados_times.items():
        base_t = times.setdefault(ab, {"abrev": ab})
        base_t.update({k: t[k] for k in ("nome", "nome_curto", "cor", "cor_alt") if t.get(k)})
        if t.get("logo"):
            base_t["logo"], base_t["logo_escuro"] = t["logo"], logo_escuro(t["logo"])
        base_t["tem_pagina"] = True
    cards_noticias = montar_noticias(times)
    for ab, t in dados_times.items():
        montar_time(t, confs, ids_com_pagina, textos_por_time, times)
        t["noticias"] = [c for c in cards_noticias if ab in c["abrevs"].split()][:5]
        escrever(SAIDA / "time" / f"{ab.lower()}.html", env.get_template("time.html").render(
            raiz="../", aba="times", t=t, titulo=t.get("nome") or ab))
    escrever(SAIDA / "times.html", env.get_template("times.html").render(
        raiz="", aba="times", confs=confs, times=times, titulo="Times"))

    escrever(SAIDA / "noticias.html", env.get_template("noticias.html").render(
        raiz="", aba="noticias", titulo="Notícias", noticias=cards_noticias,
        times_lista=sorted(({"abrev": ab, "nome": v.get("nome") or ab} for ab, v in times.items()
                            if v.get("tem_pagina")), key=lambda x: x["nome"])))

    escrever(SAIDA / "index.html", env.get_template("home.html").render(
        raiz="", aba="inicio", titulo="NFL para brasileiros",
        hub=montar_hub(semanas, atual, times, dados_times, confs, cards_noticias)))
    escrever(SAIDA / "aprenda.html", env.get_template("aprenda.html").render(
        raiz="", aba="aprenda", titulo="Aprenda: o glossário da NFL",
        termos=ler_json(SITE / "glossario.json", [])))
    (SAIDA / ".nojekyll").write_text("")
    print(f"Site gerado em _site/: {len(semanas)} semanas, {total} páginas de jogo")


if __name__ == "__main__":
    main()
