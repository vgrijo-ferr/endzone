"""Lista o que a rotina do Endzone ainda precisa escrever.

Uso: python scripts/pendentes.py
Mostra:
  - jogos finalizados que ainda não têm resumo_jogo;
  - semanas completas (todos os jogos finalizados) sem resumo_semana;
  - notícias (assuntos dos últimos 3 dias, importância 2 ou mais) ainda sem texto,
    no máximo MAX_NOTICIAS por execução, as mais importantes primeiro.
Não escreve nada; só informa.

  python scripts/pendentes.py --noticia <id>   mostra tudo o que as fontes dizem de um assunto
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.comum import RAW, chave_semana, ler_json, ler_processados, para_brasilia  # noqa: E402
from scripts import noticias  # noqa: E402

MAX_NOTICIAS = 10
IMPORTANCIA_MINIMA = 2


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


def noticias_pendentes():
    proc = ler_processados()
    return [g for g in noticias.recentes(3)
            if g["importancia"] >= IMPORTANCIA_MINIMA and g["id"] not in proc["noticias"]][:MAX_NOTICIAS]


def mostrar_assunto(ref):
    g = noticias.assunto(ref)
    if not g:
        print(f"Assunto {ref} não encontrado.")
        sys.exit(1)
    print(f"ASSUNTO {g['id']}  tipo provável: {g['tipo']}  status máximo: {g['sinal_status']}  "
          f"importância sugerida: {g['importancia']}")
    print(f"times: {', '.join(g['times']) or '-'}")
    print("jogadores: " + (", ".join(f"{a['nome']} ({a['abrev']}, {a.get('posicao') or '?'})"
                                     for a in g["atletas"]) or "-"))
    for i in g["itens"]:
        h = para_brasilia(i["publicado_utc"])
        print(f"\n[{i['fonte']}] {h:%d/%m %H:%M} (Brasília){' · ' + i['autor'] if i['autor'] else ''}")
        print(f"  título: {i['titulo']}")
        print(f"  descrição: {i['descricao'] or '-'}")
        print(f"  link: {i['link']}")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--noticia":
        mostrar_assunto(sys.argv[2])
        return
    jogos, semanas = calcular()
    news = noticias_pendentes()
    if not jogos and not semanas and not news:
        print("NADA NOVO. Não há jogos, semanas nem notícias pendentes.")
        return
    print(f"JOGOS PENDENTES ({len(jogos)}): escrever resumo_jogo em content/jogos/<id>.json")
    for arq in jogos:
        j = ler_json(arq)
        print(f"  {j['id']}  {j['visitante']['abrev']} {j['visitante']['placar']} x "
              f"{j['casa']['placar']} {j['casa']['abrev']}   dados: {arq.relative_to(RAW.parent.parent)}")
    print(f"SEMANAS PENDENTES ({len(semanas)}): escrever resumo_semana em content/semanas/<chave>.json")
    for chave, pasta in semanas:
        print(f"  {chave}   dados: {pasta.relative_to(RAW.parent.parent)}/")
    print(f"NOTÍCIAS PENDENTES ({len(news)}): escrever em content/noticias/<id>.json "
          f"(veja as fontes com: python3 scripts/pendentes.py --noticia <id>)")
    for g in news:
        print(f"  {g['id']}  [{g['importancia']}] {g['tipo']} · {g['sinal_status']} · "
              f"{', '.join(g['fontes'])}   {g['titulo_original'][:90]}")


if __name__ == "__main__":
    main()
