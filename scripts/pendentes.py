"""Lista o que a rotina do Endzone ainda precisa escrever.

Uso: python scripts/pendentes.py
Mostra:
  - jogos finalizados que ainda não têm resumo_jogo;
  - semanas completas (todos os jogos finalizados) sem resumo_semana.
Não escreve nada; só informa.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.comum import RAW, chave_semana, ler_json, ler_processados  # noqa: E402


def calcular():
    proc = ler_processados()
    jogos, semanas = [], []
    for arq_semana in sorted(RAW.glob("*/*/semana.json")):
        sem = ler_json(arq_semana)
        pasta = arq_semana.parent
        for j in sem["jogos"]:
            arq = pasta / f"jogo-{j['id']}.json"
            if j["finalizado"] and arq.exists() and j["id"] not in proc["jogos"]:
                jogos.append(arq)
        chave = chave_semana(sem["temporada"], sem["tipo_temporada"], sem["semana"])
        completos = all(j["finalizado"] and (pasta / f"jogo-{j['id']}.json").exists()
                        for j in sem["jogos"])
        if sem["jogos"] and completos and chave not in proc["semanas"]:
            semanas.append((chave, pasta))
    return jogos, semanas


def main():
    jogos, semanas = calcular()
    if not jogos and not semanas:
        print("NADA NOVO. Não há jogos nem semanas pendentes.")
        return
    print(f"JOGOS PENDENTES ({len(jogos)}): escrever resumo_jogo em content/jogos/<id>.json")
    for arq in jogos:
        j = ler_json(arq)
        print(f"  {j['id']}  {j['visitante']['abrev']} {j['visitante']['placar']} x "
              f"{j['casa']['placar']} {j['casa']['abrev']}   dados: {arq.relative_to(RAW.parent.parent)}")
    print(f"SEMANAS PENDENTES ({len(semanas)}): escrever resumo_semana em content/semanas/<chave>.json")
    for chave, pasta in semanas:
        print(f"  {chave}   dados: {pasta.relative_to(RAW.parent.parent)}/")


if __name__ == "__main__":
    main()
