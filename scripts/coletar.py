"""Coleta (sem IA): busca jogos e classificação e salva em data/raw/.

Uso:
  python scripts/coletar.py                 # semana atual, a anterior e a próxima
  python scripts/coletar.py --semana 11     # uma semana específica (temporada regular)
  python scripts/coletar.py --semana 2 --tipo 3   # playoffs, rodada 2
  python scripts/coletar.py --modo times    # só elenco, calendário e líderes (05h)
  python scripts/coletar.py --modo jogos    # só placares, resumos e classificação (22h/19h e 03h)

Só grava um arquivo quando o conteúdo muda, para não gerar commits à toa.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from fontes import espn  # noqa: E402
from scripts.comum import RAW, ler_json, pasta_semana, salvar_json  # noqa: E402


def gravar_se_mudou(caminho, dados):
    if ler_json(caminho) == dados:
        return False
    salvar_json(caminho, dados)
    return True


def coletar_semana(sb_bruto):
    placar = espn.normalizar_placar(sb_bruto)
    pasta = pasta_semana(placar["temporada"], placar["tipo_temporada"], placar["semana"])
    mudou = gravar_se_mudou(pasta / "semana.json", placar)
    novos = 0
    for jogo in placar["jogos"]:
        if not jogo["finalizado"]:
            continue
        arq = pasta / f"jogo-{jogo['id']}.json"
        existente = ler_json(arq)
        if existente and existente.get("finalizado"):
            continue  # jogo já coletado depois de terminar: não muda mais
        try:
            normal = espn.normalizar_jogo(espn.buscar_jogo(jogo["id"]))
        except Exception as e:  # um jogo com problema não derruba a coleta toda
            print(f"  ! jogo {jogo['id']}: {e}")
            continue
        normal["semana"] = placar["semana"]
        if gravar_se_mudou(arq, normal):
            novos += 1
            print(f"  + {normal['visitante']['abrev']} {normal['visitante']['placar']} x "
                  f"{normal['casa']['placar']} {normal['casa']['abrev']}  ({arq.name})")
    print(f"Semana {placar['semana']} (tipo {placar['tipo_temporada']}): "
          f"{len(placar['jogos'])} jogos, {novos} novos/atualizados")
    return placar, mudou or novos > 0


def semana_anterior(tipo, semana):
    if tipo == 2 and semana > 1:
        return 2, semana - 1
    if tipo == 3 and semana > 1:
        return 3, semana - 1
    if tipo == 3 and semana == 1:
        return 2, 18
    return None


def coletar_times():
    """Elenco, calendário e líderes dos 32 times (data/raw/<ano>/times/<SIGLA>.json)."""
    try:
        temporada = espn.buscar_placar()["season"]["year"]
        times = espn.buscar_times()
    except Exception as e:
        print(f"! times: {e}")
        return
    mudaram = 0
    for t in times:
        try:
            dados = espn.normalizar_time(t, espn.buscar_elenco(t["id"]),
                                         espn.buscar_calendario(t["id"]),
                                         espn.buscar_lideres(t["id"], temporada))
        except Exception as e:  # um time com problema não derruba os outros
            print(f"  ! {t.get('abbreviation')}: {e}")
            continue
        if gravar_se_mudou(RAW / str(temporada) / "times" / f"{dados['abrev']}.json", dados):
            mudaram += 1
    print(f"Times: {len(times)} consultados, {mudaram} atualizados")


def semana_seguinte(tipo, semana):
    if tipo == 2 and semana < 18:
        return 2, semana + 1
    if tipo == 3 and semana < 5:
        return 3, semana + 1
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--semana", type=int)
    ap.add_argument("--tipo", type=int, default=2, help="2 = temporada regular, 3 = playoffs")
    ap.add_argument("--modo", choices=["tudo", "times", "jogos"], default="tudo",
                    help="tudo (padrão), times (05h) ou jogos (22h/19h e 03h)")
    args = ap.parse_args()

    if args.modo == "times":
        coletar_times()
        return

    if args.semana:
        coletar_semana(espn.buscar_placar(args.semana, args.tipo))
    else:
        atual, _ = coletar_semana(espn.buscar_placar())
        tipo, semana = atual["tipo_temporada"], atual["semana"]
        if tipo not in (2, 3):
            print("Fora da temporada regular/playoffs: sem jogos para coletar.")
        else:
            ant = semana_anterior(tipo, semana)
            if ant:
                coletar_semana(espn.buscar_placar(ant[1], ant[0]))
            prox = semana_seguinte(tipo, semana)
            if prox:  # só a agenda (horários); não há jogos finalizados
                try:
                    coletar_semana(espn.buscar_placar(prox[1], prox[0]))
                except Exception as e:
                    print(f"! próxima rodada: {e}")

    if args.modo == "tudo":
        coletar_times()

    try:
        sb = espn.buscar_placar()
        temporada = sb["season"]["year"]
        if gravar_se_mudou(RAW / str(temporada) / "classificacao.json",
                           espn.normalizar_classificacao(espn.buscar_classificacao())):
            print("Classificação atualizada")
    except Exception as e:
        print(f"! classificação: {e}")


if __name__ == "__main__":
    main()
