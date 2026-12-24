# Saber Uber99 — o que é este pacote e como ele funciona

## O que é o sistema

O **Saber Uber99** é um controle financeiro feito para quem trabalha
dirigindo com Uber e 99: a pessoa lança os ganhos, os custos, os
quilômetros e os horários dos turnos, conclui o dia, e o sistema
devolve os números que importam — lucro do dia e do mês, valor por km,
lucro por hora, consumo do carro (km por litro), relatórios em PDF e
um dossiê pronto para colar numa inteligência artificial.

Ele roda na internet, em https://financeiro-saber.streamlit.app/, e
cada usuário entra com o próprio e-mail e senha e só enxerga os
próprios dados (a separação entre usuários é requisito permanente do
projeto: um usuário nunca pode acessar o dado de outro).

## O que tem nesta pasta

- **`app.py`** — o sistema inteiro, num arquivo só. É de propósito:
  o Streamlit Cloud publica um arquivo de entrada, e manter tudo num
  lugar só é o jeito que o sistema sempre foi publicado. (A ideia de
  dividir em módulos foi avaliada e ficou de fora — ver o fim do
  `MUDANCAS.md`, item 77.)
- **`MUDANCAS.md`** — o histórico completo de tudo que já foi mudado
  neste pacote, item por item, com "como conferir" para cada mudança.
  É o primeiro lugar para entender por que o código está do jeito que
  está.
- **`README.md`** — este arquivo.
- **`testes/testes_funcoes_puras.py`** — testes básicos das funções de
  conta e leitura de valores (as que não tocam o banco). Foram
  escritos como texto; o cabeçalho do arquivo explica como rodar.

## Como o sistema funciona por dentro

- **Linguagem e tela:** Python com **Streamlit**. O programa inteiro
  reexecuta a cada toque do usuário; por isso as leituras usam cache
  com prazo curto e uma "versão" por usuário (gravar derruba só o
  cache de quem gravou).
- **Banco de dados:** Postgres no **Supabase**, acessado por
  SQLAlchemy. Todas as consultas filtram por `usuario_id` — é isso
  que separa um usuário do outro. O endereço do banco e a senha ficam
  nos **segredos do Streamlit** (`st.secrets`), nunca no código.
- **Login:** e-mail + senha guardada com **bcrypt** (a senha em texto
  puro não é aceita). Depois de entrar, o "manter conectado" guarda um
  **bilhete de 30 dias** no navegador (cookie `saber_sessao`); no
  banco fica só o resumo (hash SHA-256) do bilhete, nunca o bilhete.
  O bilhete gira a cada entrada silenciosa e pode ser cancelado nos
  botões "Sair" e "Sair de todos os aparelhos".
- **Passos de banco automáticos:** o próprio código cria o que falta
  no banco no primeiro uso, sempre com "se não existir" (`IF NOT
  EXISTS`): a tabela de metas, a tabela dos bilhetes, as colunas de
  hora dos turnos, a coluna de litros dos lançamentos, o rastro de
  conclusão dos dias e o carimbo de revogação. A coluna morta do
  antigo link permanente (`usuarios.chave_acesso`) é removida do
  mesmo jeito. Se algum passo falhar, o sistema continua funcionando
  sem aquele recurso — nenhum deles trava o uso.
- **Relatórios:** PDF gerado com **ReportLab**; gráfico de evolução
  com **Plotly**; fuso horário sempre **America/Sao_Paulo**.
- **Dinheiro:** os totais principais são somados com `Decimal` (ver
  `somar_dinheiro` no `app.py`), para não acumular erro de centavos
  de ponto flutuante.

## Dependências (requirements.txt do repositório)

Além das bibliotecas de sempre (streamlit, pandas, sqlalchemy,
plotly, reportlab), o sistema precisa de:

```
extra-streamlit-components
```

Ela é o componente de cookies do "manter conectado" (item 43 do
`MUDANCAS.md`). Sem essa linha no `requirements.txt`, o sistema nem
abre, porque a importação fica no topo do `app.py`.

## Como publicar

O código mora no GitHub, no repositório **`saberltda/financeiro-app`**,
branch **`main`** — e o Streamlit Cloud republica o sistema sozinho a
cada mudança na `main`. Publicar é:

1. Trocar o `app.py` do repositório pelo `app.py` desta pasta.
2. Conferir que o `requirements.txt` do repositório tem a linha
   `extra-streamlit-components` (ver acima).
3. Confirmar a troca (commit) na branch `main`.
4. Esperar o Streamlit Cloud terminar de republicar e **conferir no
   ar**: entrar com e-mail e senha, recarregar a página (tem que
   continuar logado), passar pelas telas e comparar os números com os
   de antes da publicação. O `MUDANCAS.md` traz o "como conferir" de
   cada item novo da leva.

Antes de publicar uma leva nova, vale guardar o ponto de retorno: o
número do commit da `main` antes da troca. Se algo der errado, voltar
é republicar o `app.py` daquele commit.

## Pendências conhecidas (não são deste pacote)

Registradas no item 36 do `MUDANCAS.md`, para resolver no ambiente
real, no dia de uma publicação:

- **Fixar as versões das bibliotecas** no `requirements.txt`, com o
  `pip freeze` do ambiente onde o sistema roda de verdade.
- **XSRF no devcontainer** (`.devcontainer/devcontainer.json`).
- **Decisão sobre o repositório público:** hoje o repositório é
  público; manter ou fechar é decisão do dono.

## Histórico das auditorias

O sistema passou por três auditorias completas e uma revisão dedicada
de isolamento entre usuários. Os relatórios ficam na pasta
`~/workspace/saber-uber99-revisao/` (`revisao-geral.md`,
`auditoria-2.md`, `auditoria-3.md` e
`revisao-isolamento-usuarios.md`), e cada correção aplicada está
registrada, item por item, no `MUDANCAS.md` desta pasta.
