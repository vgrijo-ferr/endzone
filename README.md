# Endzone

A NFL para fãs brasileiros: resumo de cada jogo e de cada semana, no tom de
resenha, com placares e estatísticas sempre vindos dos dados (nunca da IA).

Custo zero: GitHub Pages (hospedagem), GitHub Actions (coleta e publicação) e
a tarefa agendada do seu plano Claude (quem escreve os textos).

## Como funciona

```
GitHub Actions (05:00)  →  data/raw/        dados da ESPN, sem IA
Tarefa agendada (08:40) →  content/         textos, seguindo prompts/endzone.md
                          data/processed.json  o que já foi escrito
Push na main            →  GitHub Pages     o site se reconstrói sozinho
```

| Pasta / arquivo | O que é |
|---|---|
| `fontes/espn.py` | Tudo que fala com a ESPN. Se a fonte quebrar, troque só aqui. |
| `scripts/coletar.py` | Busca jogos finalizados, box score e classificação. |
| `scripts/pendentes.py` | Lista o que ainda falta escrever. |
| `scripts/finalizar.py` | Confere os números de cada texto e registra. |
| `scripts/verificacao.py` | A regra da checagem de números. |
| `scripts/build_site.py` | Gera o site em `_site/`. |
| `prompts/endzone.md` | A voz do Endzone. |
| `ROTINA.md` | Passo a passo que a tarefa agendada segue. |
| `content/revisao/` | Textos com alerta ou número errado. Não vão para o site. |

## Rodar no seu computador

Precisa de Python 3.10 ou mais novo.

```bash
pip install jinja2
python scripts/coletar.py            # semana atual + anterior
python scripts/pendentes.py          # o que falta escrever
python scripts/finalizar.py --checar # confere os textos
python scripts/build_site.py         # gera o site
```

Depois abra `_site/index.html` no navegador.

## Publicar

Acontece sozinho: todo envio para a `main` que mexe em `content/`, `data/`,
`site/`, `scripts/` ou `fontes/` publica o site. Para forçar, vá em
**Actions → Publicar site → Run workflow**.

Para coletar fora de hora (ex.: jogo de sábado): **Actions → Coleta → Run
workflow**. Dá para escolher uma semana específica.

## Revisar um texto que foi para `content/revisao/`

1. Abra o arquivo e leia o campo `alertas`: ele diz o que não bateu.
2. Corrija o texto (ou apague o arquivo se não quiser publicar).
3. Rode `python scripts/finalizar.py --aprovar content/revisao/<arquivo>.json`.
   Ele confere de novo e, se estiver tudo certo, move para o lugar certo.
4. Envie para o GitHub.

## Trocar o prompt

Edite `prompts/endzone.md` e envie para a `main`. A próxima execução da tarefa
agendada já usa a versão nova. Mantenha a seção "Formato de saída", porque o
site e a checagem dependem dela.

## Pausar ou mudar a tarefa agendada

No app do Claude, abra **Tarefas agendadas**, escolha a do Endzone e desligue
(ou mude o horário). A coleta no GitHub continua rodando, de graça; quando você
religar, a rotina pega tudo que ficou pendente (até 16 jogos por execução).

Para pausar a coleta também: no GitHub, **Actions → Coleta → ⋯ → Disable
workflow**.

## Calendário

| Quando (Brasília) | Coleta (GitHub) | Rotina (Claude) |
|---|---|---|
| Sexta | 05:00 | 08:40 — jogo de quinta |
| Segunda | 05:00 | 08:40 — jogos de sábado e domingo |
| Terça | 05:00 | 08:40 — jogo de segunda + resumo da semana |

Fora da temporada, a coleta não encontra jogos e a rotina responde "nada novo"
(gasto mínimo).

## Observações

- Nenhuma senha ou chave fica no código. A ESPN não pede chave.
- O GitHub desliga tarefas agendadas de repositórios sem atividade por 60
  dias. Na temporada isso não acontece (a rotina faz commits); na offseason,
  se a coleta parar, é só religar em Actions.
- Escudos dos times são carregados da ESPN. Não usamos fotos de jogadores:
  cada um ganha um retrato padrão com o número da camisa e as cores do time.
