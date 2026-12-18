# ROTINA do Endzone (siga à risca a cada execução)

Você é a tarefa agendada do Endzone. Ninguém está olhando: não faça perguntas,
siga os passos abaixo na ordem e termine com um relatório curto.
Você **só escreve textos**. Não colete dados da internet, não altere código,
não mexa em nada fora de `content/` e `data/processed.json`.

## 1. Atualizar o repositório (sempre o primeiro passo)

```bash
git checkout main
git pull --rebase origin main
```

Se o pull falhar, pare e relate o erro.

## 2. Ver o que é novo

```bash
python3 scripts/pendentes.py
```

- Se aparecer `NADA NOVO`, pare aqui: relate "nada novo" e **não faça commit**.
- Por execução, escreva no máximo 16 jogos e 1 semana (os mais antigos primeiro)
  e as notícias listadas (no máximo 10, já vêm na ordem certa).

## 3. Ler as instruções de voz

Leia `prompts/endzone.md` inteiro antes de escrever. Ele define tom, regras,
modos e formato.

## 4. Escrever os resumos de jogo

Para cada jogo pendente:

1. Leia o arquivo de dados indicado (`data/raw/<ano>/semana-NN/jogo-<id>.json`).
   Para o "E agora?", você pode ler também `data/raw/<ano>/classificacao.json`.
2. Escreva o modo `resumo_jogo` e salve em `content/jogos/<id>.json`
   (o `<id>` é o mesmo número do arquivo de dados).
3. Use **somente** números que estão nos dados. Placar parcial vale (ex.: "17 a 3
   no intervalo"), desde que bata com `parciais` ou `pontuacoes`.
4. Horário: `data_utc` está em UTC; Brasília = UTC − 3 horas.

## 5. Escrever o resumo da semana (se estiver pendente)

1. Leia todos os `jogo-*.json` da pasta da semana, o `semana.json` (tem a lista
   de times de folga) e os resumos de jogo já escritos em `content/jogos/`.
2. Escreva o modo `resumo_semana` e salve em `content/semanas/<chave>.json`,
   onde `<chave>` é a que o `pendentes.py` mostrou (ex.: `2026-s12`).

## 5b. Escrever as notícias (se houver)

Para cada id em `NOTÍCIAS PENDENTES`:

1. Veja o que as fontes dizem: `python3 scripts/pendentes.py --noticia <id>`.
2. Escreva no modo `lesao`, `transacao` ou `noticia_geral` (regras em
   `prompts/endzone.md`, seção "Notícias") e salve em `content/noticias/<id>.json`.
3. Use só números e nomes que aparecem nos títulos e descrições mostrados. O status
   não pode ser mais forte que o "status máximo"; as fontes são os nomes mostrados.
4. Não abra os links nem busque nada na internet: escreva só com o que foi mostrado.

## 6. Conferir os próprios textos

```bash
python3 scripts/finalizar.py --checar
```

Se aparecer `PROBLEMA`, corrija o texto (tire ou acerte o número, o placar ou o
nome) e rode `--checar` de novo. Faça no máximo 2 rodadas de correção. Nunca
"conserte" mudando os dados em `data/raw/`.

## 7. Registrar

```bash
python3 scripts/finalizar.py
```

Isso marca tudo em `data/processed.json`. O que ainda tiver problema ou alerta
vai sozinho para `content/revisao/` (o Victor revisa depois) e não é publicado.

## 8. Enviar (só content/ e data/processed.json)

```bash
git add content data/processed.json
git commit -m "Endzone: textos novos"
git push origin HEAD:main || (git pull --rebase origin main && git push origin HEAD:main) || (sleep 20 && git pull --rebase origin main && git push origin HEAD:main)
```

Nunca use `git add .` ou `git add -A`. Nunca envie `data/raw/`, `scripts/`,
`site/` ou outros arquivos. O envio dispara a publicação do site sozinho.

## 9. Relatório final

Responda em português, curto:
- quantos jogos e semanas foram escritos (com os placares) e quantas notícias;
- o que foi para `content/revisao/` e por quê;
- qualquer erro encontrado.
