"""Gera o site estático em _site/ a partir de content/ e data/raw/.

Uso: python scripts/build_site.py
Depois abra _site/index.html no navegador para ver o resultado.

Rede de segurança: antes de publicar, cada texto passa de novo pela
checagem de números. Se falhar, ele NÃO entra no site (e o log avisa).
"""
import html
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from jinja2 import Environment, FileSystemLoader, select_autoescape  # noqa: E402

from scripts.comum import (CONTENT, FUSO, RAIZ, RAW, chave_semana, ler_json,  # noqa: E402
                           para_brasilia)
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


def retrato(camisa, cor, cor_alt):
    """Retrato padrão: silhueta com o número da camisa nas cores do time (sem fotos)."""
    n = html.escape(str(camisa or ""))
    return (
        f'<svg class="retrato" viewBox="0 0 64 64" role="img" aria-label="Camisa {n}">'
        f'<circle cx="32" cy="32" r="32" fill="{cor}"/>'
        f'<circle cx="32" cy="22" r="10" fill="rgba(0,0,0,.35)"/>'
        f'<path d="M12 60c2-14 10-22 20-22s18 8 20 22z" fill="rgba(0,0,0,.35)"/>'
        f'<text x="32" y="56" text-anchor="middle" font-size="14" font-weight="800" '
        f'fill="{cor_alt}" font-family="system-ui,sans-serif">{n}</text></svg>')


def logo_escuro(url):
    return (url or "").replace("/teamlogos/nfl/500/", "/teamlogos/nfl/500-dark/")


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
                camisas.setdefault(a["nome"], (a.get("camisa"), abrev))
    if texto:
        for n in texto.get("notas") or []:
            camisa, abrev = camisas.get(n.get("jogador"), ("", n.get("time")))
            cor, alt = cores.get(abrev or n.get("time"), ("#333333", "#ffffff"))
            n["retrato"] = retrato(camisa, cor, alt)
    jogo["quando"] = quando(jogo["data_utc"])
    jogo["status_pt"] = status_pt(jogo)
    for p in jogo.get("pontuacoes") or []:
        p["tipo_pt"] = TIPO_PONTO.get(p.get("tipo"), p.get("tipo") or "")
    return jogo


# ---------- build ----------

def main():
    env = Environment(loader=FileSystemLoader(SITE / "templates"),
                      autoescape=select_autoescape(["html"]))
    env.globals.update(CATS=CATS, ROTULOS=ROTULOS, STATS_TIME=STATS_TIME,
                       atualizado=datetime.now(FUSO).strftime("%d/%m/%Y às %Hh%M"))
    if SAIDA.exists():
        shutil.rmtree(SAIDA)
    (SAIDA / "jogo").mkdir(parents=True)
    (SAIDA / "semana").mkdir()
    shutil.copytree(SITE / "static", SAIDA / "static")

    semanas = carregar_semanas()
    total = 0
    for s in semanas:
        cards = []
        for ag in s["jogos"]:
            jogo = ler_json(s["pasta"] / f"jogo-{ag['id']}.json")
            texto = carregar_texto("jogos", ag["id"]) if jogo else None
            if jogo:
                montar_jogo(jogo, texto)
                pagina = env.get_template("jogo.html").render(
                    raiz="../", jogo=jogo, texto=texto, semana=s,
                    titulo=(texto or {}).get("titulo") or
                    f"{jogo['visitante']['nome_curto']} x {jogo['casa']['nome_curto']}")
                (SAIDA / "jogo" / f"{jogo['id']}.html").write_text(pagina, encoding="utf-8")
                total += 1
            cards.append({"agenda": ag, "jogo": jogo, "texto": texto,
                          "quando": quando(ag["data_utc"]),
                          "ordem": (-(texto or {}).get("importancia", 0), ag["data_utc"])})
        cards.sort(key=lambda c: c["ordem"])
        s["cards"] = cards
        s["resumo"] = carregar_texto("semanas", s["chave"])
        s["finalizados"] = sum(1 for c in cards if c["agenda"]["finalizado"])

    for s in semanas:
        pagina = env.get_template("semana.html").render(
            raiz="../", semana=s, semanas=semanas, titulo=s["nome"], home=False)
        (SAIDA / "semana" / f"{s['chave']}.html").write_text(pagina, encoding="utf-8")

    if semanas:
        atual = semanas[0]
        # A rodada atual pode ainda não ter resumo: mostramos o último resumo pronto.
        ultimo_resumo = next((x for x in semanas if x["resumo"]), None)
        pagina = env.get_template("semana.html").render(
            raiz="", semana=atual, semanas=semanas, titulo="NFL para brasileiros",
            home=True, ultimo_resumo=ultimo_resumo)
    else:
        pagina = env.get_template("semana.html").render(
            raiz="", semana=None, semanas=[], titulo="NFL para brasileiros", home=True)
    (SAIDA / "index.html").write_text(pagina, encoding="utf-8")
    (SAIDA / ".nojekyll").write_text("")
    print(f"Site gerado em _site/: {len(semanas)} semanas, {total} páginas de jogo")


if __name__ == "__main__":
    main()
