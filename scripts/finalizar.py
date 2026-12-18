"""Confere e registra os textos novos.

Uso:
  python scripts/finalizar.py
      Confere todo texto em content/jogos, content/semanas e content/noticias que ainda não está
      em data/processed.json. Aprovado: fica onde está e é registrado.
      Com alertas ou número que não bate: vai para content/revisao/ e é
      registrado como "revisao" (não será reescrito nem publicado).

  python scripts/finalizar.py --checar
      Só confere e lista problemas, sem mexer em nada.

  python scripts/finalizar.py --aprovar content/revisao/jogos-401873066.json
      Você revisou e corrigiu um item: ele volta para a pasta certa
      (depois de passar de novo na checagem).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.comum import (CONTENT, PROCESSADOS, RAIZ, RAW, REVISAO, agora_utc,  # noqa: E402
                           ler_json, ler_processados, salvar_json)
from scripts.verificacao import contexto, contexto_noticia, verificar  # noqa: E402
from scripts import noticias  # noqa: E402

SECOES = ("jogos", "semanas", "noticias")
_ASSUNTOS = None


def assuntos_por_id():
    """Todos os assuntos de notícia guardados (14 dias), por id; calculado uma vez só."""
    global _ASSUNTOS
    if _ASSUNTOS is None:
        _ASSUNTOS = {g["id"]: g for g in noticias.agrupar(noticias.carregar(14))}
    return _ASSUNTOS


def contexto_para(secao, ref):
    """Monta o contexto de checagem (dados permitidos) de um texto."""
    if secao == "noticias":
        g = assuntos_por_id().get(ref)
        if not g:
            return None, f"assunto {ref} não encontrado em data/raw/noticias/ (passou de 14 dias?)"
        return contexto_noticia(g), None
    if secao == "jogos":
        achados = list(RAW.glob(f"*/*/jogo-{ref}.json"))
        if not achados:
            return None, f"dados do jogo {ref} não encontrados em data/raw/"
        return contexto([ler_json(achados[0])]), None
    # semanas: ref = "2026-s11" ou "2026-p02"
    try:
        temporada, resto = ref.split("-")
        pasta = RAW / temporada / (f"semana-{resto[1:]}" if resto[0] == "s"
                                   else f"playoffs-{int(resto[1:])}")
    except ValueError:
        return None, f"nome de arquivo de semana inválido: {ref} (use 2026-s11)"
    jogos = [ler_json(p) for p in sorted(pasta.glob("jogo-*.json"))]
    if not jogos:
        return None, f"nenhum jogo coletado em {pasta.relative_to(RAIZ)}"
    extras = ler_json(RAW / temporada / "classificacao.json", {})
    return contexto(jogos, extras), None


def checar_arquivo(secao, arq):
    item = ler_json(arq)
    ctx, erro = contexto_para(secao, arq.stem)
    probs = [erro] if erro else verificar(item, ctx)
    return item, probs


def checar():
    """Só confere e mostra os problemas, sem mover nem registrar nada."""
    proc = ler_processados()
    total = 0
    for secao in SECOES:
        for arq in sorted((CONTENT / secao).glob("*.json")):
            if arq.stem in proc[secao]:
                continue
            _, probs = checar_arquivo(secao, arq)
            total += len(probs)
            print(("OK       " if not probs else "PROBLEMA ") + f"{secao}/{arq.stem}")
            for p in probs:
                print(f"         - {p}")
    print(f"\n{total} problema(s) encontrado(s).")


def finalizar():
    proc = ler_processados()
    resumo = {"publicado": 0, "revisao": 0}
    for secao, chave in ((s, s) for s in SECOES):
        for arq in sorted((CONTENT / secao).glob("*.json")):
            ref = arq.stem
            if ref in proc[chave]:
                continue
            item, probs = checar_arquivo(secao, arq)
            item.setdefault("gerado_em", agora_utc())
            if probs or item.get("alertas"):
                item["alertas"] = list(item.get("alertas") or []) + probs
                destino = REVISAO / f"{secao}-{ref}.json"
                salvar_json(destino, item)
                arq.unlink()
                proc[chave][ref] = {"estado": "revisao", "em": agora_utc(),
                                    "arquivo": str(destino.relative_to(RAIZ))}
                resumo["revisao"] += 1
                print(f"REVISÃO  {secao}/{ref}")
                for p in item["alertas"]:
                    print(f"         - {p}")
            else:
                salvar_json(arq, item)
                proc[chave][ref] = {"estado": "publicado", "em": agora_utc(),
                                    "arquivo": str(arq.relative_to(RAIZ))}
                resumo["publicado"] += 1
                print(f"OK       {secao}/{ref}")
    salvar_json(PROCESSADOS, proc)
    print(f"\nAprovados: {resumo['publicado']} | Para revisão: {resumo['revisao']}")


def aprovar(caminho):
    arq = Path(caminho).resolve()
    secao, ref = arq.stem.split("-", 1)
    item = ler_json(arq)
    item["alertas"] = []
    destino = CONTENT / secao / f"{ref}.json"
    salvar_json(destino, item)
    _, probs = checar_arquivo(secao, destino)
    if probs:
        destino.unlink()
        print("Ainda há problemas; o item continua em revisão:")
        for p in probs:
            print(f"  - {p}")
        sys.exit(1)
    arq.unlink()
    proc = ler_processados()
    proc.setdefault(secao, {})
    proc[secao][ref] = {"estado": "publicado", "em": agora_utc(),
                        "arquivo": str(destino.relative_to(RAIZ))}
    salvar_json(PROCESSADOS, proc)
    print(f"Aprovado: {destino.relative_to(RAIZ)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--aprovar")
    ap.add_argument("--checar", action="store_true")
    a = ap.parse_args()
    if a.aprovar:
        aprovar(a.aprovar)
    elif a.checar:
        checar()
    else:
        finalizar()
