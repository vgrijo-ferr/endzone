"""Fonte: notícias da NFL (JSON da ESPN e RSS do ProFootballTalk e da CBS).

O RSS da ESPN volta vazio para o GitHub Actions; o JSON da ESPN cobre o mesmo conteúdo.

Tudo que fala com os sites de notícia fica aqui. O resto do projeto lê o
formato normalizado de `normalizar_*`:

  {"id", "titulo", "descricao", "link", "fonte", "publicado_utc", "autor",
   "times": ["PHI"], "atletas": [{"id", "nome", "abrev"}],
   "tipo_provavel": "lesao" | "transacao" | "noticia_geral",
   "sinal_status": "CONFIRMADO" | "REPORTADO" | "RUMOR", "idioma": "en"}

Guardamos só título, descrição curta e link. O texto da matéria fica no site
de origem: o Endzone escreve a própria versão e manda o leitor para a fonte.
"""
import hashlib
import html
import json
import re
import time
import urllib.request
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime

from fontes.espn import USER_AGENT

ESPN_NEWS = "https://site.api.espn.com/apis/site/v2/sports/football/nfl/news"
RSS = {
    "ProFootballTalk": "https://profootballtalk.nbcsports.com/feed/",
    "CBS Sports": "https://www.cbssports.com/rss/headlines/nfl/",
}

# Palavras-chave (em inglês, a língua das fontes). Ordem importa: lesão antes de transação.
CHAVES_LESAO = [
    r"injur", r"\btorn\b", r"\btear\b", r"\bACL\b", r"\bMCL\b", r"achilles", r"concussion",
    r"hamstring", r"\bankle\b", r"\bknee\b", r"shoulder", r"\bgroin\b", r"fracture",
    r"\bbroken\b", r"surgery", r"\bMRI\b", r"sprain", r"ruled out", r"\bquestionable\b",
    r"\bdoubtful\b", r"out for the season", r"season-ending", r"\bIR\b", r"injured reserve",
    r"\bhurt\b",
]
CHAVES_TRANSACAO = [
    r"\btrade[sd]?\b", r"\bsign(s|ed|ing)?\b", r"re-sign", r"\breleas(e|es|ed)\b",
    r"\bwaive[sd]?\b", r"\bclaim(s|ed)?\b", r"\bcut(s)?\b", r"extension", r"\bcontract\b",
    r"\bacquir(e|es|ed)\b", r"practice squad", r"\bactivat(e|es|ed)\b", r"\bfired\b",
    r"\bhire[sd]?\b", r"\bsuspend(s|ed)?\b", r"suspension", r"\bbench(es|ed)\b",
]
CHAVES_RUMOR = [
    r"\brumor", r"\bcould\b", r"\bmight\b", r"expected to", r"\binterest(ed)?\b",
    r"\bconsider(s|ing)?\b", r"\blinked\b", r"\bpossible\b", r"\bpotential\b",
    r"\bspeculat", r"\bwould\b", r"\bweighing\b", r"\bexploring\b",
]
CHAVES_REPORTADO = [
    r"\bsources?\b", r"reportedly", r"according to", r"\bper\b", r"told ESPN", r"\breports?\b",
    r"\binsider\b", r"\bSchefter\b", r"\bRapoport\b", r"\bPelissero\b", r"\bGarafolo\b",
]
# Conteúdo de aposta fica de fora (regra 6 do prompt: não incentivar apostas).
APOSTAS = re.compile(r"promo code|\bodds\b|\bbet(s|ting)?\b|sportsbook|kalshi|draftkings|"
                     r"fanduel|bet365|caesars|betmgm|\bparlay|\bprops?\b|\bspread\b|"
                     r"\bpicks?\b.*\b(against|vs\.?)\b|prediction|best bets|gambl", re.I)

CHAVES_CONFIRMADO = [
    r"\bannounc(e|es|ed)\b", r"\bofficial(ly)?\b", r"team said", r"league said",
    r"\bconfirm(s|ed)\b", r"ruled out", r"placed on", r"\bactivated\b", r"\bwaived\b",
    r"\breleased\b", r"\bsigned\b", r"\bnamed\b",
]


def _get(url, aceita="application/json", tentativas=3):
    ultimo = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": aceita})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception as e:  # rede instável: espera e tenta de novo
            ultimo = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"Falha ao buscar {url}: {ultimo}")


# ---------- busca ----------

def buscar_espn(team_id=None, limite=50):
    url = f"{ESPN_NEWS}?limit={limite}" + (f"&team={team_id}" if team_id else "")
    return json.loads(_get(url).decode("utf-8"))


def buscar_rss(fonte):
    return _get(RSS[fonte], aceita="application/rss+xml, application/xml, text/xml")


# ---------- normalização ----------

def _limpar(texto, limite=400):
    """Tira HTML e espaços extras; corta descrições longas (guardamos só um resumo curto)."""
    t = re.sub(r"<[^>]+>", " ", html.unescape(texto or ""))
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > limite:
        t = t[:limite].rsplit(" ", 1)[0] + "…"
    return t


def _id(link):
    base = re.sub(r"[?#].*$", "", (link or "").strip().lower()).rstrip("/")
    return hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def _tem(padroes, texto):
    return any(re.search(p, texto, flags=re.IGNORECASE) for p in padroes)


def classificar(titulo, descricao):
    """Tipo provável e sinal de status, só por palavras-chave (a rotina confere).
    O tipo vem do título; a descrição só decide quando o título não diz nada."""
    tudo = f"{titulo} {descricao}"
    tipo = "noticia_geral"
    for texto in (titulo, descricao):
        if _tem(CHAVES_LESAO, texto):
            tipo = "lesao"
        elif _tem(CHAVES_TRANSACAO, texto):
            tipo = "transacao"
        if tipo != "noticia_geral":
            break
    # Especulação conta só no título (perguntas, "could", "might"); "rumor" vale em qualquer parte.
    if _tem(CHAVES_RUMOR, titulo) or titulo.rstrip().endswith("?") or _tem([r"\brumor"], tudo):
        status = "RUMOR"
    elif _tem(CHAVES_REPORTADO, tudo):
        status = "REPORTADO"
    elif _tem(CHAVES_CONFIRMADO, tudo):
        status = "CONFIRMADO"
    else:
        status = "REPORTADO"  # a fonte publicou, mas sem anúncio oficial no texto
    return tipo, status


def aposta(titulo, descricao):
    return bool(APOSTAS.search(f"{titulo} {descricao}"))


class Marcador:
    """Encontra times e jogadores citados, usando os elencos já coletados."""

    def __init__(self, times):
        # times: lista de dicts no formato de data/raw/<ano>/times/<SIGLA>.json
        self.por_espn_id = {str(t["id"]): t["abrev"] for t in times}
        self.padroes_time = []
        self.atletas = {}
        for t in times:
            nomes = {t["nome"], t["nome_curto"]}
            self.padroes_time.append((t["abrev"], re.compile(
                r"\b(" + "|".join(re.escape(n) for n in nomes) + r")\b")))
            for grupo in (t.get("elenco") or {}).values():
                for a in grupo:
                    self.atletas.setdefault(a["nome"], {"id": a["id"], "nome": a["nome"],
                                                        "abrev": t["abrev"],
                                                        "posicao": a.get("posicao")})
        # Um regex só com todos os nomes (mais longos primeiro) é bem mais rápido.
        nomes = sorted(self.atletas, key=len, reverse=True)
        self.re_atletas = re.compile(r"\b(" + "|".join(re.escape(n) for n in nomes) + r")\b") \
            if nomes else None

    def marcar(self, texto, times_extra=(), atletas_extra=()):
        times = [ab for ab in times_extra if ab]
        for ab, rx in self.padroes_time:
            if rx.search(texto) and ab not in times:
                times.append(ab)
        achados = {}
        for nome in atletas_extra:
            if nome in self.atletas:
                achados[nome] = self.atletas[nome]
        if self.re_atletas:
            for m in self.re_atletas.finditer(texto):
                achados.setdefault(m.group(1), self.atletas[m.group(1)])
        atletas = list(achados.values())
        for a in atletas:
            if a["abrev"] not in times:
                times.append(a["abrev"])
        return times, atletas


def _item(titulo, descricao, link, fonte, publicado, autor, marcador,
          times_extra=(), atletas_extra=()):
    titulo, descricao = _limpar(titulo, 200), _limpar(descricao)
    if not titulo or not link or aposta(titulo, descricao):
        return None
    times, atletas = marcador.marcar(f"{titulo} {descricao}", times_extra, atletas_extra)
    tipo, status = classificar(titulo, descricao)
    return {"id": _id(link), "titulo": titulo, "descricao": descricao, "link": link.strip(),
            "fonte": fonte, "publicado_utc": publicado, "autor": _limpar(autor, 80),
            "times": times, "atletas": atletas, "tipo_provavel": tipo,
            "sinal_status": status, "idioma": "en"}


def normalizar_espn(dados, marcador):
    itens = []
    for a in dados.get("articles") or []:
        if a.get("premium"):  # ESPN+: o leitor não consegue abrir sem assinatura
            continue
        link = ((a.get("links") or {}).get("web") or {}).get("href")
        try:
            pub = _iso(parsedate_to_datetime(a["published"])) if "," in a.get("published", "") \
                else a["published"][:16] + "Z"
        except Exception:
            continue
        times_extra, atletas_extra = [], []
        for c in a.get("categories") or []:
            if c.get("type") == "team":
                tid = str(c.get("teamId") or (c.get("team") or {}).get("id") or "")
                times_extra.append(marcador.por_espn_id.get(tid))
            elif c.get("type") == "athlete":
                atletas_extra.append((c.get("athlete") or {}).get("description")
                                     or c.get("description"))
        it = _item(a.get("headline"), a.get("description"), link, "ESPN", pub,
                   a.get("byline"), marcador, times_extra, atletas_extra)
        if it:
            itens.append(it)
    return itens


def normalizar_rss(conteudo, fonte, marcador):
    raiz = ET.fromstring(conteudo)
    dc = "{http://purl.org/dc/elements/1.1/}creator"
    itens = []
    for el in raiz.iter("item"):
        try:
            pub = _iso(parsedate_to_datetime(el.findtext("pubDate")))
        except Exception:
            continue
        it = _item(el.findtext("title"), el.findtext("description"), el.findtext("link"),
                   fonte, pub, el.findtext(dc) or el.findtext("author"), marcador)
        if it:
            itens.append(it)
    return itens
