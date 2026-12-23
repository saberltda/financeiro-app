# Pacote de melhorias de experiência (UX) — Saber Uber99

Arquivo novo: `app.py` (3.012 linhas; o original tinha 1.835).
Foram 43 mudanças: as 15 primeiras de experiência de uso, as demais de uso (itens 10 a 30) vindas da segunda auditoria, os itens 31 a 36 de segurança, vindos da primeira revisão, e o item 43, que troca o link permanente de acesso pelo "manter conectado" com bilhete de 30 dias — tudo aprovado pelo Diego em 23/12/2026. Dos itens de segurança, 4 foram aplicados no código (itens 31 a 34), 1 era a exceção expressa do Diego (item 35: o link permanente de acesso ficava exatamente como estava — decisão revista pelo próprio Diego no mesmo dia, no item 43, depois que o login por e-mail e senha voltou a funcionar) e 1 reúne passos que só dá para fazer no dia da publicação (item 36). Antes desta etapa, nenhuma regra de login ou de segurança tinha sido tocada, além da reconferência de assinatura do item 25 (C12), que é justamente o comportamento aprovado na auditoria. Atenção aos passos de banco, todos automáticos e protegidos com "se não existir": item 11 (três colunas novas em `dias_fechados`), item 27 (tabela nova `metas_usuario`) e item 28 (duas colunas novas de hora em `turnos_km`) — detalhes em cada item.

Como conferir no olho, no geral: depois de publicar, abra o sistema no celular e no computador, entre normalmente, passe por todas as telas (Operação do Dia, Turnos, Ganhos e custos, Despesas, Concluir o dia, Histórico e Indicadores) e compare com o comportamento de hoje. Os números de todas as telas têm que ser exatamente os mesmos de antes — o que muda é a arrumação no celular, a leitura dos valores, a rapidez e o gráfico novo.

---

## 1. Cartões de resumo cabem 2 por linha no celular
- **Onde:** bloco de estilos `<style>` no começo do arquivo.
- **O que era:** as fileiras de cartões (Receitas/Despesas/Lucro/KM etc.) ficavam em 3–4 colunas sempre; no celular os números ficavam apertados.
- **O que ficou:** em telas estreitas (até 640px), as fileiras que contêm cartões de métrica quebram para 2 cartões por linha. No computador, nada muda. Fileiras que não são de cartões (botões, listas) não foram mexidas, para não deformar as telas.
- **Como conferir:** no celular, abrir a Operação do Dia e a tela de Indicadores: os cartões aparecem 2 por linha, com os números legíveis. No computador, continua tudo lado a lado como antes.

## 2. Valor "1.234" agora é lido como R$ 1.234,00
- **Onde:** função `converter_valor`.
- **O que era:** "1.234" (ponto sem vírgula) era lido como R$ 1,23 — erro silencioso que distorcia lucro e relatórios.
- **O que ficou:** sem vírgula, grupos de exatamente 3 dígitos depois do ponto são milhar: "1.234" = 1234 e "1.234.567" = 1234567. Os formatos que já funcionavam continuam iguais: "1.234,56", "1234,56", "1234.56" (ponto decimal com 1–2 casas) e "50,00".
- **Como conferir:** lançar uma receita de teste digitando `1.234` e ver se entra R$ 1.234,00; depois apagar o lançamento. Testar também `250.50` (tem que entrar R$ 250,50) e `1.234,56` (R$ 1.234,56).

## 3. Telas do dia buscam no banco só o dia exibido
- **Onde:** funções `carregar_dados` e `carregar_turnos_km` (ganharam os parâmetros opcionais `data_ini` e `data_fim`), `obter_contexto_dia` e `buscar_ultimo_turno_anterior_aberto`.
- **O que era:** a cada abertura, o sistema carregava TODO o histórico do usuário e filtrava o dia em memória.
- **O que ficou:** as telas do dia (Operação, Turnos, Ganhos e custos, Despesas, Concluir o dia) pedem ao banco só o dia mostrado; a procura do "turno de ontem aberto" pede só o dia anterior. Sem período informado, as funções se comportam como antes.
- **Como conferir:** usar as telas do dia normalmente, trocando entre Hoje/Ontem/calendário: turnos, lançamentos e totais iguais aos de antes. Abrir um turno hoje sem fechar e conferir que o aviso de "turno do dia anterior em aberto" continua aparecendo no dia seguinte.

## 4. Indicadores busca só o período escolhido
- **Onde:** tela de Indicadores e a nova função `obter_intervalo_dados`.
- **O que era:** Indicadores filtrava em memória o histórico inteiro; os períodos "Tudo" e "Personalizado" dependiam desse histórico carregado.
- **O que ficou:** Indicadores pede ao banco só o período selecionado. Para "Tudo" e "Personalizado", uma consulta leve traz só a primeira e a última data com lançamento (sem trazer lançamento nenhum).
- **Como conferir:** abrir Indicadores e trocar entre Hoje, 7 dias, 30 dias, Mensal, Anual, Tudo e Personalizado: cartões, tabela e exportações (CSV, PDF e Dossiê) com os mesmos números de antes em cada período.

## 5. Aba Histórico carrega o histórico completo só dentro dela
- **Onde:** aba "Histórico Financeiro" da tela inicial (a carga global no meio do arquivo foi removida).
- **O que era:** o histórico completo era carregado a cada abertura, em qualquer tela, mesmo sem abrir o Histórico.
- **O que ficou:** a carga completa acontece só dentro da aba Histórico — a busca dela cobre todos os lançamentos, por isso ela continua precisando de tudo. As outras telas não pagam mais esse custo.
- **Como conferir:** na aba Histórico, pesquisar uma categoria antiga e conferir que os lançamentos aparecem e que editar/excluir continua funcionando.

## 6. Gráfico de evolução nos Indicadores
- **Onde:** tela de Indicadores, logo abaixo dos cartões de KM e acima de "Lançamentos Detalhados". Usa o plotly, que já estava importado e nunca era usado.
- **O que era:** a tela só tinha cartões e tabela, nenhum gráfico.
- **O que ficou:** um gráfico de barras verde (Receitas) e vermelho (Despesas) por dia do período; em períodos maiores que 62 dias, as barras resumem por semana. Nada foi removido da tela.
- **Como conferir:** abrir Indicadores em "Últimos 30 dias" e em "Anual": o gráfico aparece acima da tabela, com valores batendo com os cartões de Faturamento e Despesas.

## 7. Textos em português do Brasil
- **Onde:** três textos de tela.
- **O que era → o que ficou:**
  - Tela de login: "Introduza seu e-mail e senha cadastrados:" → "**Digite** seu e-mail e senha cadastrados:"
  - Seletor de data: "A gerir o dia:" → "**Dia selecionado:**"
  - Aba Histórico: "A exibir X de Y lançamentos" → "**Exibindo** X de Y lançamentos"
- **Como conferir:** sair e entrar de novo (texto do login), e olhar o seletor de data e a aba Histórico.

## 8. Concluir o dia: ganhos e despesas pendentes na mesma tela
- **Onde:** tela "🏁 Concluir o dia" (TELA 3), dentro do formulário de fechamento do dia (`form_fechamento_geral_dia_...`).
- **O que era:** o formulário só trazia os campos dos ganhos que faltavam; das despesas, mostrava apenas uma linha de resumo ("Despesas já registradas neste dia: R$ X (N itens)") e a pessoa precisava sair da tela pelo botão "🔴 Ir para Despesas do dia" para lançar qualquer custo.
- **O que ficou:** logo abaixo dos ganhos, o mesmo formulário ganhou a seção "🔴 Despesas (custos do dia)", montada do mesmo jeito que a tela Despesas do dia já montava: categorias fixas (Combustível, Lavagem, SemParar do dia) já lançadas aparecem bloqueadas com valor e observação, e as que faltam aparecem como campo em branco para preencher, além dos campos "Outro custo (R$)" e "Especifique o outro custo". Ao clicar em "✅ Concluir o dia", os ganhos e os custos preenchidos são validados juntos e gravados de uma só vez, pela mesma função `salvar_fechamento_em_lote` que já existia, e só então o dia é marcado como fechado — exatamente como já acontecia com os ganhos. O texto de orientação no topo da tela foi ajustado para dizer que dá para completar ganhos e custos ali mesmo. O botão "🔴 Ir para Despesas do dia" continua existindo abaixo do formulário, porque a tela de despesas segue sendo o lugar de editar uma despesa e de lançar despesa avulsa; ele só não é mais necessário para preencher o que falta no fechamento.
- **Como conferir:** num dia ainda não concluído, com algum ganho e algum custo por lançar, abrir "Concluir o dia": conferir que as duas seções aparecem no mesmo formulário; preencher um valor em cada uma e concluir; reabrir o dia (ou olhar Ganhos do dia e Despesas do dia) e confirmar que os dois lançamentos entraram com os valores certos. Conferir também que uma categoria de custo já lançada aparece bloqueada, igual à tela Despesas do dia.

## 9. Editar despesa passa a editar os ganhos também, no mesmo lugar
- **Onde:** tela "🔴 Despesas do dia" (TELA 4), no botão de edição da lista do dia; e um retoque na lista de escolha do modal `modal_editar_lancamento_dia`.
- **O que a inspeção encontrou:** o sistema tem um modal de edição do dia (`modal_editar_lancamento_dia`) que já edita qualquer lançamento — ele mostra o tipo com bolinha verde (ganho) ou vermelha (custo) e salva pela mesma função `atualizar_registro` de sempre. O problema era só o que cada tela entregava para ele: na tela "💵 Ganhos e custos do dia", o botão "✏️ Editar item" já abria o modal com o dia inteiro (ganhos e custos juntos); mas na tela "🔴 Despesas do dia", o botão "✏️ Editar despesa" abria o mesmo modal só com as despesas. Quem estava cuidando das despesas e queria corrigir um ganho era obrigado a sair da tela e ir para "Ganhos e custos do dia".
- **O que ficou:** na tela de Despesas do dia, o botão virou "✏️ Editar lançamento do dia" e abre o mesmo modal com **todos os lançamentos do dia** (ganhos e custos), igual ao que a tela de Ganhos e custos já fazia. O salvamento não mudou em nada: continua sendo o `atualizar_registro` que o modal já usava, sem nenhuma lógica nova de gravação. Se o dia tiver ganhos mas nenhuma despesa, o botão agora aparece mesmo assim (com um aviso curto de que a edição é a mesma para ganhos e custos) — antes ele nem aparecia. Para deixar claro o que é ganho e o que é custo dentro do modal, a lista de escolha de cada item ganhou a bolinha verde/vermelha na frente do nome (antes a bolinha só aparecia depois de selecionar o item). A lista de despesas da tela continua mostrando só as despesas, porque essa tela é a de despesas; o que unificou foi a edição.
- **Como conferir:** num dia com pelo menos um ganho e uma despesa, abrir "Despesas do dia" e apertar "✏️ Editar lançamento do dia": a lista de escolha tem que mostrar os dois tipos, com bolinha verde nos ganhos e vermelha nos custos. Escolher um ganho, mudar o valor e salvar; conferir na tela "Ganhos e custos do dia" que o valor mudou. Testar também um dia só com ganhos: na tela de Despesas, o botão de edição aparece mesmo sem despesa nenhuma.

## 10. Histórico não edita nem apaga lançamento de dia concluído (auditoria 2, C1)
- **Onde:** aba "⚙️ Histórico Financeiro" da tela inicial, na lista de lançamentos.
- **O que era:** os botões de editar (✏) e excluir (🗑️) do Histórico funcionavam para qualquer lançamento, inclusive de dias já concluídos — a trava do "dia fechado" só valia nas telas do dia. Dava para mexer num dia fechado e ele continuava marcado como concluído, com totais diferentes dos que foram fechados.
- **O que ficou:** cada lançamento da lista confere a mesma trava das outras telas (`verificar_dia_fechado_banco`). Se o dia do lançamento está concluído, os botões somem e aparece "🔒 Dia concluído" no lugar. Para mexer, a pessoa reabre o dia pelo caminho normal ("Corrigir o dia", na tela Concluir o dia) — e aí a edição volta a aparecer.
- **Como conferir:** concluir um dia com lançamentos; abrir a aba Histórico e procurar um lançamento desse dia: tem que aparecer "🔒 Dia concluído", sem botões. Lançamentos de dias não concluídos continuam com editar/excluir normais. Depois, reabrir o dia em "Corrigir o dia" e voltar ao Histórico: os botões voltam.

## 11. Rastro de conclusão e reabertura do dia (auditoria 2, C2) — TEM PASSO DE BANCO
- **Onde:** funções `marcar_dia_fechado_banco` e `reabrir_dia_fechado_banco`, as novas funções de apoio `_garantir_colunas_rastro_dias_fechados`, `_registrar_conclusao_dia`, `_registrar_reabertura_dia` e `obter_rastro_dia_fechado`; e duas legendas novas na tela "🏁 Concluir o dia".
- **O que era:** a tabela `dias_fechados` guardava só a data e o sim/não. Não havia como saber quando um dia foi concluído, quando foi reaberto, nem quantas vezes — depois de corrigir e concluir de novo, parecia que nada tinha acontecido.
- **O que ficou:** ao concluir, o sistema grava data e hora da conclusão; ao reabrir ("Corrigir o dia"), grava data e hora da reabertura e soma 1 no contador de reaberturas. Na tela Concluir o dia: dia concluído mostra a legenda "🕒 Concluído em dd/mm/aaaa às hh:mm"; dia reaberto para correção mostra o aviso "✏️ Este dia já foi concluído em ... e está reaberto para correção (reaberto N vez(es))".
- **Passo de banco envolvido:** são três colunas novas na tabela `dias_fechados` — `concluido_em` (data/hora), `reaberto_em` (data/hora) e `qtd_reaberturas` (número). Elas são criadas pelo próprio sistema na primeira conclusão ou reabertura depois da publicação, com `ADD COLUMN IF NOT EXISTS` (se já existirem, nada acontece). Toda essa parte é "melhor esforço": se o banco não aceitar criar as colunas, concluir e reabrir continuam funcionando como hoje, só sem o rastro — nada quebra. Os dias concluídos antes desta mudança ficam sem horário de conclusão (o registro começa a valer da publicação para frente).
- **Como conferir:** concluir um dia e olhar a legenda "🕒 Concluído em ..." com o horário certo (horário de São Paulo). Clicar em "Corrigir o dia": aparece o aviso de que o dia está reaberto para correção, com o contador de reaberturas. Concluir de novo: o horário de conclusão atualiza.

## 12. Turno esquecido aparece + aviso de pendências ao entrar (auditoria 2, C3 + N2)
- **Onde:** função `buscar_ultimo_turno_anterior_aberto`, a nova função `buscar_pendencias_usuario`, o aviso no topo da tela inicial e o título/texto da janela de fechar turno anterior.
- **O que era:** a procura por turno aberto esquecido olhava só o dia anterior — e só era feita se o dia atual ainda não tivesse nenhum turno. Turno aberto de 2+ dias atrás sumia para sempre: ficava "em curso", o km dele não entrava em total nenhum e ninguém era avisado. E nada na tela inicial avisava de dia passado com movimento sem concluir.
- **O que ficou:** (1) a procura agora acha o turno aberto mais recente em qualquer dia anterior, até 90 dias atrás, e roda sempre que a pessoa abre um turno novo (não só quando o dia está vazio); a janelinha que oferece fechar o turno antigo mostra a data verdadeira dele. (2) Ao entrar no sistema, se houver pendência, aparece no topo da tela inicial um aviso amarelo simples — "⏰ Pendências: você tem N dia(s) com movimento sem concluir e 1 turno em aberto de dd/mm/aaaa (iniciado em X km)" — com botão "🚗 Ir para Turnos de trabalho" quando há turno aberto. O aviso nunca trava o uso; sem pendência, nada aparece. A procura cobre os últimos 90 dias.
- **Como conferir:** deixar um turno aberto, "esquecer" por 2 dias (ou lançar num dia antigo sem fechar) e entrar no sistema: o aviso aparece na tela inicial com a data certa do turno. Abrir um turno novo: a janela oferece fechar o turno esquecido com o odômetro atual. Deixar um dia passado com lançamento sem concluir: o aviso conta esse dia. Concluir tudo: o aviso some.

## 13. Fechamento do dia contando certo: categoria repetida soma e "Outro" guarda o nome (auditoria 2, C4 + C5)
- **Onde:** tela "🏁 Concluir o dia" — a montagem do mapa `categorias_lancadas_hoje` e o salvamento dos campos "Outra receita" e "Outro custo" do formulário de fechamento.
- **O que era:** (C4) se a mesma categoria era lançada duas vezes no dia (ex.: "Particular" R$ 80 e R$ 50), o campo bloqueado da tela de concluir mostrava só um dos valores, porque o mapa guardava só o último lançamento de cada categoria — enquanto o total do dia estava certo e a tela de Despesas somava. (C5) a "Outra receita" do fechamento era salva com a categoria literal "Outro" e o nome que a pessoa escreveu ia para a observação — gorjeta, entrega particular e qualquer ganho extra caíam todos no mesmo saco "Outro" nos Indicadores, no PDF e no Dossiê.
- **O que ficou:** (C4) o mapa do fechamento soma os valores repetidos da categoria e junta as observações com "; ", exatamente como a tela de Despesas já fazia — o campo bloqueado agora mostra a soma, igual ao total do dia. (C5) a "Outra receita" e o "Outro custo" do fechamento passam a ser salvos com o nome que a pessoa escreveu como categoria (igual ao lançamento avulso e à despesa avulsa, que já faziam certo); se a pessoa preencher o valor e deixar o nome em branco, o sistema avisa "Informe o nome..." e não conclui até preencher.
- **Observação (não mexido, fora do que foi aprovado):** o formulário rápido da tela "Despesas do dia" (o "Outro custo" de lá) ainda salva a categoria literal "Outro" — o item aprovado falava só do fechamento. Se um dia quiserem, é o mesmo ajuste de duas linhas.
- **Como conferir:** lançar a mesma categoria de ganho duas vezes no dia e abrir "Concluir o dia": o campo bloqueado mostra a soma dos dois valores. No fechamento, preencher "Outra receita" com um valor e escrever "Gorjeta" em "Especifique": concluir e olhar nos Indicadores/Histórico — o lançamento aparece na categoria "Gorjeta", não em "Outro". Testar também valor preenchido com o nome em branco: aparece o aviso e o dia não conclui.

## 14. Indicadores com comparativo do período anterior (auditoria 2, N1)
- **Onde:** tela "📊 Indicadores de Performance Operacional", nos cartões de resumo.
- **O que era:** os cartões mostravam só o período escolhido; para saber se estava melhor ou pior, a pessoa tinha que decorar os números ou abrir a tela duas vezes trocando o período.
- **O que ficou:** cada cartão principal ganhou, embaixo do valor, a variação percentual contra o período anterior de mesmo tamanho (terminando no dia anterior ao início do período atual), com a setinha e a cor do próprio Streamlit: verde para melhora e vermelho para piora; nas Despesas e no Custo/KM a cor é invertida (subir é ruim, aparece vermelho; cair é bom, aparece verde). Vale para Faturamento, Despesas, Lucro, KM Trabalhados, R$/KM, Custo/KM e Lucro/KM. Quando o período anterior está zerado (sem base de comparação), o cartão fica sem seta, como antes. Os cartões por KM só mostram a variação quando os dois períodos têm km registrado. A margem do período, que ficava embaixo do Lucro, mudou para a legenda logo abaixo dos cartões, junto com as datas do período anterior usado na comparação — nenhuma informação saiu da tela. A comparação usa só dados que já existiam, buscados com as mesmas funções de sempre.
- **Como conferir:** abrir Indicadores em "Últimos 30 dias" com movimento nos dois períodos: cada cartão mostra a variação (ex.: "+12%") e a legenda indica as datas do período anterior e a margem atual. Trocar para um período cujo anterior esteja vazio (ex.: os primeiros dias de uso): os cartões aparecem sem seta. Conferir um cartão na mão: somar o período anterior equivalente e comparar a porcentagem.

---

## 15. Indicadores: o filtro de categorias vale para a tela inteira (auditoria 2, C6)
- **Onde:** tela de Indicadores.
- **O que era:** o filtro "Filtrar por Categoria" só valia para a tabela, o CSV e o PDF. Os cartões de resumo e o Dossiê para IA mostravam o período **sem** filtro — dois documentos do mesmo período que não batiam entre si, sem nenhum aviso.
- **O que ficou:** o filtro aparece agora **antes dos cartões** e vale para tudo na tela: cartões, comparativo com o período anterior, gráfico, tabela, CSV, PDF e Dossiê usam a mesma base filtrada. O filtro saiu do bloco da tabela (onde estava duplicado) e foi para o início da tela.
- **Como conferir:** em Indicadores, desmarcar "Combustível" no filtro: os cartões de Despesas/Lucro mudam na hora, e o CSV, o PDF e o Dossiê baixados batem com os cartões da tela.

## 16. Indicadores: o PDF só é gerado quando a pessoa pede (auditoria 2, C7)
- **Onde:** tela de Indicadores, botão do PDF.
- **O que era:** o relatório PDF inteiro era montado a cada abertura da tela, a cada troca de período e a cada mudança no filtro — só para deixar o botão de baixar pronto. Em períodos grandes, cada toque pagava esse custo.
- **O que ficou:** existe um botão "📄 Gerar Relatório (PDF)": o relatório só é montado no clique. Depois de gerado, aparece o botão de baixar. Se o período ou o filtro mudar, o botão de baixar some (a assinatura do recorte não bate mais) e é preciso gerar de novo — assim ninguém baixa um PDF achando que é do recorte atual.
- **Como conferir:** abrir Indicadores e trocar de período várias vezes: a tela responde na hora. Clicar em "Gerar Relatório (PDF)" e depois em "Baixar o PDF gerado": o arquivo sai com o período e o filtro da tela.

## 17. Seletor de data não aceita dia no futuro (auditoria 2, C8)
- **Onde:** função `renderizar_seletor_data` (todas as telas do dia) e o período "Personalizado" dos Indicadores.
- **O que era:** o calendário não tinha data máxima: dava para lançar receita, km e até concluir um dia que ainda não aconteceu. No Personalizado, data inicial depois da final só mostrava "nenhum lançamento", sem explicar.
- **O que ficou:** os dois calendários param em hoje (fuso America/Sao_Paulo, o mesmo do sistema). Se a data inicial do Personalizado ficar depois da final, um aviso explica e a ordem é ajustada automaticamente.
- **Como conferir:** no seletor de data de qualquer tela, tentar ir além de hoje: o calendário não deixa. Nos Indicadores, em Personalizado, pôr a data inicial depois da final: aparece o aviso de ordem ajustada.

## 18. Conferência do odômetro entre um dia e outro (auditoria 2, C9)
- **Onde:** tela de Turnos (ao abrir turno novo), modal "Editar Turno de KM" e a nova função `buscar_ultimo_km_final_antes`.
- **O que era:** nada comparava o km inicial de um turno com o último km final já registrado: digitar 84.500 depois de um fechamento em 85.000 abria o turno em silêncio. E apagar o campo "KM Final" na edição reabria o turno em silêncio, tirando o km dos totais sem ninguém avisar.
- **O que ficou:** ao abrir um turno com km inicial **menor** que o último km final registrado (busca nos últimos 90 dias), aparece um aviso claro pedindo para corrigir ou clicar de novo para confirmar — avisa, mas não trava (o odômetro pode ter voltado de verdade). Na edição, apagar o KM Final mostra o aviso "salvar assim reabre o turno" e pede um segundo clique no Salvar.
- **Como conferir:** fechar um turno em 85.000 e tentar abrir outro com 84.500: aparece o aviso; clicar de novo em "Iniciar novo turno" abre mesmo assim. Editar um turno fechado, apagar o KM Final e salvar: aparece o aviso de reabertura antes de gravar.

## 19. "Dias trabalhados" conta também os dias que só tiveram km (auditoria 2, C10)
- **Onde:** `gerar_relatorio_pdf` e `gerar_dossie_ia`.
- **O que era:** havendo qualquer lançamento no período, os dias trabalhados eram contados só pelas datas dos lançamentos; dias com turno/km e sem lançamento ficavam fora, e as médias "lucro por dia" e "km por dia" saíam maiores que o real.
- **O que ficou:** dia trabalhado é a **união** dos dias com lançamento e dos dias com turno/km, nos dois documentos.
- **Como conferir:** num período com um dia só de km (turno fechado, nenhum lançamento), o PDF e o Dossiê contam esse dia nos "dias trabalhados".

## 20. Histórico: botão "Mostrar mais" (auditoria 2, C11)
- **Onde:** aba "Histórico Financeiro" da tela inicial.
- **O que era:** a lista cortava em 40 lançamentos e não existia caminho para ver do 41 em diante.
- **O que ficou:** enquanto houver mais lançamentos, um botão "⬇️ Mostrar mais lançamentos" aparece no fim da lista e mostra mais 40 por clique, até o fim do histórico (a legenda "Exibindo X de Y" acompanha).
- **Como conferir:** na aba Histórico, com mais de 40 lançamentos, clicar em "Mostrar mais": a lista cresce de 40 em 40.

## 21. Resumo por categoria dentro do PDF (auditoria 2, N3)
- **Onde:** `gerar_relatorio_pdf`, nova seção "3. Resumo por Categoria" (a lista detalhada virou a seção 4).
- **O que era:** o Dossiê para IA já somava receitas e despesas por categoria, com percentuais; o PDF não tinha nada disso — só os cartões gerais e a lista lançamento por lançamento.
- **O que ficou:** o PDF ganhou duas tabelas — "De onde veio o dinheiro (receitas por categoria)" e "Para onde foi o dinheiro (despesas por categoria)" — com valor e % do total de cada tipo, usando as mesmas somas do Dossiê.
- **Como conferir:** gerar o PDF de um período com várias categorias: a seção 3 mostra as duas tabelas somando os mesmos totais dos cartões.

## 22. Série dia a dia no Dossiê para IA (auditoria 2, N4)
- **Onde:** `gerar_dossie_ia`, nova seção "4. Série dia a dia do período".
- **O que era:** o Dossiê calculava até o dia da semana de cada lançamento (a coluna `dia_semana`) e nunca usava; o arquivo terminava nos totais por categoria, sem a evolução diária.
- **O que ficou:** uma linha por dia com movimento no período: data, dia da semana, receitas, despesas, lucro e km do dia. Dias só com km entram com financeiro zerado.
- **Como conferir:** baixar o Dossiê de um período de vários dias: a seção 4 lista dia por dia, e a soma das linhas bate com os totais do resumo.

## 23. Cartão "combustível por km" e peso de cada custo (auditoria 2, N5)
- **Onde:** tela de Indicadores, logo abaixo dos cartões por km.
- **O que era:** a tela mostrava o custo total por km, sem separar o combustível; e o peso de cada despesa sobre a receita só existia dentro do Dossiê.
- **O que ficou:** cartão "⛽ Combustível/KM" (só quando há km no período) e uma linha com cada despesa como % da receita do período, em ordem da maior para a menor. Os dois respeitam o filtro de categorias da tela (item 15).
- **Como conferir:** em Indicadores, num período com km e abastecimentos: aparece o Combustível/KM e a linha de pesos (ex.: "Combustível: 32,0%").

## 24. Proteção contra lançamento duplicado e valor estranho (auditoria 2, N6)
- **Onde:** nova função `aviso_lancamento_estranho` e o modal "⚠️ Confira antes de gravar"; aplicada no lançamento novo do modal "📝 Lançamentos do Dia", na despesa avulsa da tela de Despesas e, na forma de barrar com explicação, nos formulários em lote (Concluir o dia e despesas rápidas).
- **O que era:** nada impedia salvar duas vezes o mesmo lançamento (toque repetido, dúvida se salvou) nem percebia um valor com um zero a mais.
- **O que ficou:** ao gravar um lançamento avulso, se já existir um igual no mesmo dia (mesmo tipo, categoria e valor) ou se o valor for 5× ou mais a média daquela categoria no histórico da pessoa (com pelo menos 3 lançamentos), abre um aviso pedindo confirmação — **nada é bloqueado**: confirmar grava, cancelar volta. Nos formulários em lote, item idêntico a um que já existe no dia é barrado com a explicação e o caminho certo (lançar pelo avulso, onde a confirmação existe), porque formulário em lote não tem etapa de confirmação.
- **Como conferir:** lançar "Particular" de R$ 50 e tentar lançar o mesmo de novo no mesmo dia: aparece o aviso. Lançar um valor muito acima do comum da categoria (ex.: média de R$ 100, lançar R$ 600): aparece o aviso do zero a mais.

## 25. Quem é desativado não continua usando até sair (auditoria 2, C12)
- **Onde:** nova função `verificar_usuario_ativo_banco`, chamada logo depois do login, no corpo principal do sistema.
- **O que era:** o campo "ativo" da assinatura só era conferido na hora de entrar; com a sessão aberta, o sistema nunca reconferia — assinatura cancelada com a pessoa dentro, ela seguia usando até clicar em Sair.
- **O que ficou:** a cada abertura/rerun do sistema, a assinatura é reconferida no banco; se estiver inativa, aparece "Sua assinatura está inativa ou cancelada" e a sessão cai na hora. Se a consulta ao banco falhar, ninguém é derrubado (a função devolve "ativo" em caso de erro). O login em si não mudou.
- **Como conferir:** com uma conta de teste, desativar o usuário no banco com a sessão aberta e tocar em qualquer botão: o acesso cai com o aviso. (Conferência destrutiva — fazer só com conta de teste.)

## 26. Período sem km mostra aviso, não "R$ 0,00 por km" (auditoria 2, C13)
- **Onde:** cartões por km dos Indicadores, cartões de km do PDF e linhas por km do Dossiê.
- **O que era:** período com lançamentos e nenhum km fechado mostrava R$ 0,00 em R$/KM, Custo/KM e Lucro/KM — que se lê como "faturou zero por km", quando a verdade é "não há km para calcular".
- **O que ficou:** sem km no período, os três valores mostram "—"; nos Indicadores aparece ainda um aviso "Sem km registrado neste período: os valores por km não podem ser calculados", e no Dossiê as linhas dizem "— (sem km registrado no período)".
- **Como conferir:** abrir Indicadores num período com lançamentos e nenhum turno fechado: os cartões por km mostram "—" e o aviso aparece.

## 27. Metas de lucro com barra de progresso (auditoria 2, N8)
- **Onde:** tela de Indicadores (bloco "🎯 Minha meta mensal de lucro" e a barra abaixo dos cartões) e as novas funções `obter_meta_lucro_mensal`/`salvar_meta_lucro_mensal`.
- **O que era:** o sistema era só um caderno do passado: não existia meta nenhuma.
- **O que ficou:** a pessoa define a meta de lucro do mês (um valor por usuário); os Indicadores mostram "🎯 Meta do mês: R$ X de R$ Y (Z%)" com a barra de progresso do mês atual, respeitando o filtro de categorias da tela. Deixar o campo vazio e salvar remove a meta.
- **Passo de banco:** a tabela nova `metas_usuario` (usuario_id, meta_lucro_mensal) é criada automaticamente com "IF NOT EXISTS" no primeiro uso. Se o banco não aceitar, a meta não aparece e o resto segue igual.
- **Como conferir:** em Indicadores, abrir "Minha meta mensal de lucro", salvar R$ 6.000: a barra aparece com o lucro do mês atual sobre a meta.

## 28. Ganho por hora trabalhada (auditoria 2, N9)
- **Onde:** formulários de abrir e fechar turno (tela de Turnos), modal "Editar Turno de KM", resumo do dia, Indicadores e as funções de turno (`abrir_novo_turno`, `fechar_turno`, `editar_turno_banco`, `calcular_horas_turnos`).
- **O que era:** o turno guardava só o odômetro; sem horário, não existia ganho por hora.
- **O que ficou:** campos **opcionais** "Hora de início" (ao abrir o turno) e "Hora de término" (ao fechar), também editáveis depois no modal do turno. Onde houver turno com as duas horas, o sistema soma as horas (turno que cruza a meia-noite conta certo) e mostra: no resumo do dia, "Horas trabalhadas" e "Lucro por hora"; nos Indicadores, os cartões "🕒 Horas trabalhadas" e "💵 Lucro por hora" do período. Campo vazio = aquele turno simplesmente não entra na conta. Detalhe: se ao abrir o turno houver um turno anterior esquecido e abrir o modal de fechar o anterior, a hora de início digitada não é aproveitada nesse caminho (o turno novo nasce pelo modal, sem hora — dá para completar depois na edição do turno).
- **Passo de banco:** as colunas `hora_inicial` e `hora_final` (tipo TIME) são criadas na tabela `turnos_km` com "IF NOT EXISTS" na primeira gravação com hora. Se o banco não aceitar, a gravação cai para o jeito antigo, sem hora, e nada quebra.
- **Como conferir:** abrir um turno com hora de início 07:30, fechar com 18:45 e concluir as contas do dia: o resumo do dia mostra 11,2 h (11h15) e o lucro por hora; nos Indicadores do mesmo período, os dois cartões aparecem.

## 29. Categorias livres lembradas (auditoria 2, N7)
- **Onde:** nova função `categorias_livres_usuario`; aplicada no modal "📝 Lançamentos do Dia" (campo "Outro"), na despesa avulsa da tela de Despesas e no modal de edição de lançamento.
- **O que era:** cada "Outro" era digitado do zero; com o tempo nasciam "Estacionamento", "estacionamento" e "Estacionamento " como categorias diferentes, e os relatórios por categoria separavam o que era para somar junto.
- **O que ficou:** ao escolher "Outro", aparece a lista "Ou reaproveite uma categoria que você já usou", com as categorias livres que **aquele usuário** já criou naquele tipo (receita/despesa). Escolher uma usa a grafia guardada; a opção "(digitar uma nova)"/"(usar o nome digitado)" mantém o comportamento de antes.
- **Como conferir:** criar uma categoria livre (ex.: "Estacionamento") num lançamento; no próximo lançamento com "Outro", ela aparece na lista de sugestões.

## 30. Cópia completa dos dados (backup) em um clique (auditoria 2, N10)
- **Onde:** aba "Histórico Financeiro" da tela inicial, bloco "💾 Cópia completa dos seus dados (backup)".
- **O que era:** só dava para baixar recortes por período, e o CSV dos Indicadores nem inclui os turnos/km. O histórico inteiro do motorista morava só dentro do sistema.
- **O que ficou:** o botão "💾 Preparar cópia completa" monta um arquivo JSON único com **todos** os lançamentos, **todos** os turnos/km e os dias fechados **do próprio usuário logado** (nada de outro usuário entra), e o botão "📥 Baixar cópia completa (JSON)" baixa o arquivo.
- **Como conferir:** na aba Histórico, preparar e baixar a cópia: o arquivo abre como texto com as três listas ("lancamentos", "turnos_km", "dias_fechados") e a contagem bate com o histórico da conta.

---

## 31. Login só aceita senha com criptografia (primeira revisão, A1) — ⚠️ LEIA ANTES DE PUBLICAR
- **Onde:** funções `autenticar_usuario_senha` (login) e `atualizar_senha_usuario` (troca de senha).
- **O que era:** as duas consultas aceitavam a senha de dois jeitos: conferindo a forma criptografada (bcrypt, o jeito certo) **ou** comparando a senha digitada com o texto puro guardado na coluna (`OR senha_hash = :senha`). Na prática, senha gravada sem criptografia entrava — e ficava legível para qualquer pessoa que visse o banco.
- **O que ficou:** só o jeito certo. A comparação com o texto puro saiu das duas consultas; agora só entra senha que confira com o bcrypt. **Nenhuma migração automática foi criada, de propósito:** migrar sozinho exigiria confiar justamente no texto puro, que é a falha sendo fechada.
- **⚠️ IMPACTO — quem estiver com a senha no formato antigo fica de fora:** se algum usuário ainda tiver a senha gravada em texto puro no banco, depois da publicação essa pessoa **não consegue entrar, nem trocar a senha** (a troca confere a senha atual do mesmo jeito novo). Para ela voltar, o administrador precisa gravar uma senha nova para ela direto no banco, já no formato certo (`crypt('nova_senha', gen_salt('bf'))`). Como hoje só o Diego usa o sistema, o cuidado prático é um só: **antes de publicar, conferir o formato da senha dele no banco** — se o conteúdo da coluna `senha_hash` começa com "$2", é bcrypt e está tudo certo; se dá para ler a senha escrita, é texto puro e a redefinição precisa ser feita junto com a publicação, para ele não ficar trancado para fora.
- **Como conferir:** com uma conta de teste cuja senha esteja em bcrypt, entrar normalmente e depois trocar a senha: os dois caminhos funcionam como antes. (Conferir o caso "texto puro não entra mais" é destrutivo por natureza — só fazer com conta de teste descartável.)

## 32. Limite de tentativas no login e senha mínima de 8 (primeira revisão, M1)
- **Onde:** tela de login (`verificar_login`), as novas funções `_registro_tentativas_login`, `_login_bloqueado_segundos`, `_registrar_erro_login` e `_limpar_erros_login`, e o modal "Alterar Senha".
- **O que era:** nada limitava as tentativas de senha — um programa podia testar senhas sem parar. E a senha nova podia ter só 6 caracteres.
- **O que ficou:** depois de **5 senhas erradas seguidas no mesmo e-mail**, aquele e-mail fica **10 minutos sem conseguir entrar, nem com a senha certa** — a tela mostra "Muitas tentativas com a senha errada. Aguarde X minuto(s)". A contagem fica na memória do servidor (`st.cache_resource`), então vale para todas as sessões do processo, não só para a aba de quem está tentando; quando o login dá certo, a contagem daquele e-mail zera. **Limitação registrada:** se o servidor reiniciar, a contagem zera junto (a alternativa seria tabela nova no banco; para o tamanho atual do sistema, a memória basta). A senha nova agora exige **no mínimo 8 caracteres** (o texto do campo e a mensagem de erro foram ajustados de 6 para 8).
- **Como conferir:** com uma conta de teste, errar a senha 5 vezes: a partir da tentativa seguinte aparece a mensagem de espera com os minutos, e nem a senha certa entra até passar os 10 minutos. Depois, trocar a senha tentando uma de 7 caracteres (tem que recusar) e uma de 8 (tem que aceitar).

## 33. Erros de banco registrados, e a trava do dia concluído fecha para o lado seguro (primeira revisão, M2)
- **Onde:** `autenticar_usuario_senha`, `atualizar_senha_usuario` e `verificar_dia_fechado_banco`; no topo do arquivo, o registro de erros (`logging`, com o nome "saber_uber99").
- **O que era:** os erros eram engolidos em silêncio. Na autenticação, não dava para distinguir "senha errada" de "banco fora do ar". Pior: se a consulta da trava do dia concluído falhasse, a função respondia "dia aberto" — a proteção abria sozinha justamente quando algo estava errado.
- **O que ficou:** os três pontos agora gravam o erro de verdade no log do servidor (`logger.exception`), para dar para investigar depois. E a trava do dia mudou de lado: sem conseguir conferir, `verificar_dia_fechado_banco` responde **dia FECHADO** — na dúvida, trava, nunca abre. **Ressalva:** essa função tem cache de 5 minutos; se o banco cair e voltar, a resposta "fechado" pode durar até 5 minutos (qualquer gravação no dia — concluir ou reabrir — limpa o cache na hora).
- **Como conferir:** a conferência prática exige simular o banco fora do ar; o comportamento esperado é: o dia aparece travado (somente leitura), ninguém consegue editar lançamento daquele dia, e o erro aparece no log do servidor (no Streamlit Cloud, em "Manage app" → "Logs").

## 34. Texto digitado pela pessoa não quebra mais o relatório em PDF (primeira revisão, M3)
- **Onde:** função `gerar_relatorio_pdf`.
- **O que era:** o nome do motorista, a categoria, o tipo e a observação de cada lançamento entravam crus nos textos do PDF (os `Paragraph` do ReportLab). O ReportLab lê "<", ">" e "&" como marcação: uma observação comum, como "pão < queijo" ou "A & B", podia dar erro e impedir a emissão do relatório justamente no período daquele lançamento.
- **O que ficou:** os quatro textos passam por um tratamento (`xml_escape`) que neutraliza esses símbolos antes de montar o PDF. Números, datas e totais não mudaram — não são texto livre.
- **Como conferir:** lançar uma observação de teste escrita `pão < queijo & manteiga`, gerar o PDF daquele período: o relatório sai normalmente e a observação aparece escrita por extenso na tabela.

## 35. Link permanente de acesso — MANTIDO, por decisão expressa do Diego (primeira revisão, A2)
- **O que a revisão apontava:** a chave no endereço da página (`?acesso=...`) funciona como um login que nunca vence: quem tiver o link entra na conta sem senha, e clicar em "Sair" não invalida a chave.
- **O que foi decidido:** em 23/12/2026 o Diego decidiu **manter o link permanente exatamente como está**, porque ele usa esse link. Portanto **nada** foi mexido neste ponto: as funções da chave (`garantir_chave_acesso`, `buscar_usuario_por_chave`), o login pelo link, a colocação da chave no endereço após o login por senha e o botão "Sair" continuam idênticos ao que já estavam neste pacote. Fica registrado que o risco apontado pela revisão continua existindo, por escolha do dono.

## 36. Versões das bibliotecas, XSRF e repositório público — passos do dia da publicação (primeira revisão, A3, M7 e M8)
Estes três itens são de segurança, foram aprovados, mas **não dava para aplicar dentro desta pasta** — ficam como passos obrigatórios no dia de publicar:
- **Versões fixadas (A3):** a pasta do pacote só tem o `app.py` — não existe `requirements.txt` aqui. E fixar versão exige escrever os números que estão rodando **hoje** no servidor; chutar um número neste pacote poderia fazer o sistema nem abrir. **Passo:** no ambiente onde o sistema roda, listar as versões instaladas (o comando `pip freeze` mostra todas) e gravar o `requirements.txt` do repositório com essas versões exatas para `streamlit`, `pandas`, `plotly`, `sqlalchemy`, `psycopg[binary]` e `reportlab`. Depois, abrir o sistema uma vez para conferir que subiu igual.
- **XSRF (M7):** a configuração que desliga a proteção contra requisições forjadas (`--server.enableXsrfProtection false`) fica no arquivo `.devcontainer/devcontainer.json`, que também não está nesta pasta. **Passo:** tirar esse parâmetro do arquivo no repositório — ou, no mínimo, garantir que ele nunca seja usado no servidor de verdade, só no ambiente de desenvolvimento.
- **Repositório público (M8):** não é código, é configuração do GitHub. Tornar o repositório privado esconde o mapa do sistema, mas pode afetar alguma publicação automática ligada a ele, se existir. **Passo:** o Diego decide no GitHub, depois de conferir se há alguma automação apontando para o repositório.

---

## O que NÃO foi aplicado, e por quê

**Limpeza de cache por usuário (parte do item de rapidez da revisão, M6).**
A ideia era que, ao gravar um lançamento, só o cache daquele usuário fosse limpo, em vez de limpar o cache inteiro de todo mundo (`carregar_dados.clear()`, `carregar_turnos_km.clear()` etc.). Isso **não foi aplicado**: o Streamlit só oferece, de forma pública e suportada, a limpeza total do cache de uma função — não existe comando oficial para limpar "só as entradas de um usuário". As entradas do cache já são separadas por usuário e por período (cada combinação tem sua própria chave), então ninguém vê dado de outro; o `.clear()` geral foi mantido porque tirá-lo faria o próprio usuário não enxergar o que acabou de salvar. O ganho principal de rapidez (buscar só o período) foi aplicado nas mudanças 3, 4 e 5.

**Todo o resto ficou fora de propósito**, porque não é experiência de uso: dinheiro em `Decimal` (M5), reorganização do arquivo em módulos (B1) e testes (B3). Nada disso foi mexido neste pacote.

**Atualização (segurança, 23/12/2026):** parte do que esta seção listava como fora entrou depois, por aprovação expressa do Diego — são os itens 31 a 36 da lista de mudanças: login só com bcrypt (A1), limite de tentativas e senha mínima de 8 (M1), erros registrados no log e trava do dia concluído fechando para o lado seguro (M2) e texto escapado no PDF (M3). O link permanente de acesso (A2) ficou como está por decisão do Diego (item 35), e versões/XSRF/repositório público viraram passos do dia da publicação (item 36). Continuam fora: dinheiro em `Decimal` (M5), reorganização em módulos (B1) e testes (B3).

---

## 43. Link permanente aposentado: entra o "manter conectado" com bilhete de 30 dias (primeira revisão, A2 — decisão revista pelo Diego)
- **O que mudou na decisão:** o item 35 registrou a decisão de manter o link permanente porque o Diego usava esse link — era a entrada garantida dele. Em 23/12/2026, com o login por e-mail e senha funcionando de novo (ele trocou a senha por dentro do sistema e o acesso foi testado e confirmado), o Diego aprovou trocar o link por um "manter conectado" que não desloga toda hora, mas sem a porta aberta do link. Este item substitui o item 35; o ponto de retorno no GitHub é o commit `4b5be37` (a versão com as 42 mudanças, sem esta troca).
- **Onde:** importações no topo (`hashlib` e `extra_streamlit_components`), o bloco novo logo após a criação do `engine` (constantes `COOKIE_SESSAO_NOME`/`COOKIE_SESSAO_DIAS` e o `cookie_manager`), as funções novas `_agora_sp_sem_fuso`, `_garantir_tabela_sessoes`, `_hash_token_sessao`, `criar_sessao_lembrete`, `buscar_usuario_por_token_sessao`, `revogar_sessao_lembrete`, `revogar_todas_sessoes_lembrete` e `_apagar_cookie_sessao`, a função `verificar_login`, o trecho logo após o login (onde a chave era escrita no endereço) e a barra superior (botões).
- **O que era:** o endereço da página carregava a chave da conta (`?acesso=...`): abrir o endereço logava sem senha, a chave nunca vencia, clicar em "Sair" não invalidava a chave, e depois do login por senha a chave era escrita de volta no endereço para manter a sessão ao recarregar.
- **O que ficou:**
  - **O login pelo endereço acabou.** O parâmetro `?acesso=` não é mais lido na abertura, e a chave não é mais escrita no endereço depois do login por senha nem em nenhum outro momento. Endereço antigo com a chave não entra mais.
  - **Bilhete de 30 dias no navegador.** Quando o login por e-mail e senha dá certo, o sistema sorteia um bilhete (`secrets.token_urlsafe(32)`), grava no navegador um cookie chamado `saber_sessao` com validade de 30 dias e guarda no banco **só o resumo (hash SHA-256)** do bilhete — o bilhete em si nunca é gravado no banco. Ao reabrir ou recarregar, o sistema confere o bilhete contra o banco e entra em silêncio, sem pedir senha.
  - **Tabela nova `sessoes_lembrete`** (passo de banco automático, criada com `CREATE TABLE IF NOT EXISTS` no primeiro uso, igual à tabela de metas do item 27): `id` serial, `usuario_id`, `token_hash`, `criado_em`, `expira_em` e `revogado` (começa falso). Os horários seguem o padrão do arquivo: hora de São Paulo sem fuso. Se a criação falhar, o bilhete simplesmente não funciona e o login por senha segue sozinho.
  - **Prazo e cancelamento de verdade.** Bilhete vencido (30 dias) ou revogado não entra. O botão **"🚪 Sair"** agora revoga o bilhete daquele navegador no banco e apaga o cookie — sair desliga mesmo, diferente do link. E nasceu o botão **"🔒 Sair de todos os aparelhos"**, ao lado de "Alterar Senha" e "Sair": revoga todos os bilhetes do usuário de uma vez, apaga o cookie e desloga; a próxima entrada em qualquer aparelho volta a pedir e-mail e senha.
  - **Tentativa de cookie sem loop.** Na abertura sem sessão, a conferência do cookie acontece no máximo uma vez por sessão: o componente de cookies pode devolver a lista vazia na primeira passada (ainda carregando), então a tentativa só é dada por feita quando um token aparece, e o código nunca chama `rerun` por causa do cookie. Sem token, nenhuma consulta ao banco é feita.
  - **A chave antiga virou legado, sem apagar nada.** As funções `garantir_chave_acesso` e `buscar_usuario_por_chave` continuam definidas no arquivo, mas **nenhum caminho de login as usa mais** (a chamada que gerava a chave dentro de `autenticar_usuario_senha` foi retirada). A coluna `usuarios.chave_acesso` não foi tocada. Apagar as funções e a coluna é limpeza futura, só com aprovação do Diego.
- **Dependência nova:** `extra-streamlit-components` (componente de cookies `CookieManager`). **A pasta deste pacote não tem `requirements.txt`**, então a linha precisa entrar no `requirements.txt` do repositório no dia da publicação, junto com os passos do item 36: `extra-streamlit-components`. Sem ela, o sistema nem abre (a importação fica no topo do arquivo).
- **⚠️ A conferência final é no uso.** Esta mudança foi conferida por leitura do código, sem rodar o sistema. O login por e-mail e senha (bcrypt, item 31) **não foi mexido** e continua sendo a entrada garantida: se o bilhete falhar por qualquer motivo (componente de cookies, navegador que bloqueia cookie, tabela que não criou), a tela de login aparece e a pessoa entra com e-mail e senha como hoje. **Como conferir depois de publicar:** (1) entrar com e-mail e senha; (2) recarregar a página e reabrir o endereço limpo (sem nada depois do `.app/`) — tem que continuar logado, sem pedir senha; (3) clicar em "Sair", recarregar — tem que pedir e-mail e senha; (4) entrar de novo, clicar em "Sair de todos os aparelhos" e conferir que deslogou; (5) abrir o endereço antigo com `?acesso=` — **não** pode entrar sozinho; (6) conferir no banco que a tabela `sessoes_lembrete` foi criada e que a coluna `token_hash` guarda um resumo (texto de 64 caracteres), nunca o bilhete.
