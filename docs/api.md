# API REST

Base: `/api/`. Autenticação por sessão ou token. Para ferramentas (MCP, scripts), gere um token com nome em Perfil → Tokens da API (`/perfil/tokens/`) e mande `Authorization: Bearer prumo_…`; a chave só aparece ao criar e pode ser revogada a qualquer momento (revogada ou inválida dá `401`). Também vale o token único do DRF: `POST /api/token/` com `username` e `password`, depois `Authorization: Token <token>`. Cada usuário só vê os próprios dados.

## Caixa de entrada e clarificação

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `POST /captura/` `{texto, origem?}` | Captura sem decidir nada. `origem`: texto, audio, foco, whatsapp, mcp, api | M02, M03, M09 |
| `GET /captura/?status=pendente\|todos` | Caixa de entrada | M15 |
| `POST /captura/{id}/clarificar/` | Vira tarefa. Obrigatórios: `titulo`, `proxima_acao`, `area`. Opcionais: `prazo`, `prazo_rigido`, `blocos_estimados`, `esforco`, `respostas_importancia`, `pessoas: [{pessoa, relacao}]`, `projeto`, `porque`, `como`, `contexto` | M16 |
| `POST /captura/{id}/lista-rapida/` `{area, minutos≤10}` | Tarefa leve sem triagem | M15, M17 |
| `POST /captura/{id}/descartar/` | Descarta | M15 |

## Tarefas

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET/POST /tarefas/`, `GET/PATCH/DELETE /tarefas/{id}/` | CRUD; prioridade recalculada a cada gravação. `PATCH` com `status=concluida` numa tarefa aberta passa pela conclusão abaixo, com `status=aberta` numa concluída, pela reabertura, e com `status=cancelada` numa aberta, pelo cancelamento. Filtros: `status`, `area`, `projeto`, `esforco` | M04 |
| `GET /tarefas/{id}/prioridade/` | Nota, faixa, folga, destino, explicação e as 4 perguntas | M05 |
| `POST /tarefas/{id}/concluir/` | Conclui, grava `concluida_em` e o evento `concluida` e remove os blocos ainda planejados. Devolve a tarefa; `400` se ela não estiver aberta | M17, M18 |
| `POST /tarefas/{id}/reabrir/` | Volta a aberta, limpa `concluida_em`, grava o evento `reaberta` e recalcula a prioridade. Devolve a tarefa; `400` se ela não estiver concluída | M18 |
| `POST /tarefas/{id}/adiar/` `{para?, motivo?}` | Não planeja antes de `para` (padrão amanhã): grava `adiada_ate`, soma 1 em `adiamentos`, apaga os blocos planejados antes dessa data e grava o evento `adiada`. `400` se não estiver aberta ou se `para` não for depois de hoje | M04 |
| `POST /tarefas/{id}/cancelar/` `{motivo?}` | Status `cancelada`, apaga os blocos planejados e grava o evento `cancelada`; some dos planos futuros. `400` se não estiver aberta | M04 |
| `GET /tarefas/{id}/historico/` | Eventos da tarefa `[{tipo, em, dados}]`, mais antigos primeiro | M18 |

## Dia e foco

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET /hoje/?dia=AAAA-MM-DD` | Capacidade, ocupação, blocos, tarefas leves, `eventos` do calendário (`titulo`, `inicio`, `fim`, `dia_inteiro`, `local`, `calendario`; os de dia inteiro primeiro) e `rotinas` (as ocorrências do dia, abertas e concluídas, como tarefas; hoje, gera as que faltam). A capacidade já desconta os eventos com horário e as rotinas com horário preferido | M01, D01 |
| `POST /hoje/gerar/?dia=` | Refaz os blocos ainda não iniciados a partir das prioridades. Hoje, o primeiro bloco começa depois da hora atual (arredondada para 5 min) e dos blocos já feitos, e só cabe o que resta da jornada. Nenhum bloco cai em cima de um evento do calendário | M01 |
| `POST /hoje/meu-dia-quebrou/?dia=` `{blocos_uteis, motivo?}` | Mantém hoje o que cabe, move o resto e devolve as expectativas em risco | M13, M14 |
| `POST /hoje/meu-dia-quebrou/simular/?dia=` `{blocos_uteis}` | A mesma proposta, sem gravar nada | M14 |
| `GET /semana/` | Dias da semana (de hoje até sexta; no fim de semana, a próxima) com `dia`, `capacidade`, `planejados`, `blocos` (campos do bloco) e `rotinas` (`[{rotina, nome, horario, duracao_min, concluida}]`, as rotinas ativas do dia pelo horário; `horario` `null` se não tiver), mais a `proposta` pendente ou `null`: `{id, inicio, capacidade, dias: {dia: [{tarefa, blocos}]}, nao_couberam: [{tarefa, blocos}], ajustada}` | M28, D04 |
| `POST /semana/propor/` | Nova proposta (algoritmo, sem IA externa): distribui os blocos das tarefas abertas pelos dias até a capacidade. Troca a pendente. `201` com a proposta | M28 |
| `POST /semana/mover/` `{tarefa, de?, para?}` | Move a tarefa entre dias da proposta (`de`/`para` vazios = não couberam). `400` se ela não está em `de` ou o dia não é da semana; `404` sem proposta | M28, D04 |
| `POST /semana/aprovar/` | Vira blocos com horário, dia a dia, trocando os planejados e não iniciados. A tarefa que o usuário pôs num dia entra antes das que a proposta tinha posto ali. Devolve `{blocos, nao_couberam}` (`nao_couberam`: ids das tarefas que não couberam por inteiro); `404` sem proposta | M28 |
| `GET /blocos/em-foco/` | O bloco em foco agora (campos do bloco) ou `204` sem corpo | M07, M08 |
| `POST /blocos/{id}/iniciar/` `{minutos?, checklist?}` | Começa o foco. `minutos` (1 a 180) muda a duração do bloco; `checklist` guarda os itens marcados em M07 no evento `iniciada` | M07, M08 |
| `POST /blocos/{id}/concluir/` `{resultado: concluiu\|avancou\|nao_avancou, blocos_restantes?, nova_proxima_acao?}` | Fecha o bloco e atualiza a tarefa | M11 |
| `POST /blocos/{id}/sair/` `{motivo}` | Interrompe e registra | M12 |

## Revisão

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET /revisao/diaria/?dia=` | Planejado vs. real, minutos focados, imprevistos, distrações | M25 |
| `POST /revisao/diaria/?dia=` `{atencao, intencao_amanha, notas?}` | Salva a revisão com as métricas do dia | M25 |

## Cadastros

`/areas/`, `/projetos/`, `/rotinas/`, `/pessoas/` (CRUD, ver acima; em `/projetos/` criar e editar passam pelos serviços `criar_projeto` e `atualizar_projeto`, e `inicio` é gravável, sem campo na tela (decisão #142); em `/rotinas/` a `recorrencia` é uma RRULE validada, com `400` se não servir, `inicio` é só leitura e `DELETE` cancela a ocorrência aberta) e `GET/PATCH /perfil/` (jornada, pico de energia, folga diária, duração do bloco, pesos e provedor de IA). `DELETE /areas/{id}/` devolve `409` se a área tiver tarefas, projetos ou rotinas, e `POST /areas/` põe a área nova no fim da ordem (M30).

## Pessoas e aguardando

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET/POST /pessoas/`, `GET/PATCH/DELETE /pessoas/{id}/` | CRUD com `nome`, `papel`, `email`, `whatsapp`, `teams` e `cadencia_dias` (1 a 60, padrão 3). `?busca=` filtra pelo nome. Excluir tira os vínculos, não as tarefas | M22 |
| `GET /pessoas/{id}/resumo/` | `pessoa`, `espera_de_voce` (`[{tarefa, titulo, prazo, folga, em_risco}]`), `voce_espera` (itens do aguardando), `minha_pontualidade` e `pontualidade_dela` (`{total, no_prazo, pct, atraso_medio}`), `ultimo_contato` e `proxima_cobranca` | M23 |
| `GET /aguardando/` | O que você espera dos outros, tarefas abertas: `{vinculo, tarefa, titulo, pessoa, pessoa_nome, dias, ultima_cobranca, proxima_cobranca, cobrar_hoje}`, cobrar hoje primeiro | M22 |
| `POST /aguardando/{vinculo}/cobrei/` | Registra a cobrança agora (evento `cobranca` na tarefa) e devolve o item com a próxima data. `400` se o vínculo não é "eu dependo dela" ou a tarefa não está aberta | M22, M23 |
| `POST /vinculos/{id}/mensagem/` `{novo?}` | Redige a mensagem de cobrança ("eu dependo dela") ou de renegociação ("depende de mim"): `{id, vinculo, pessoa, motivo, texto, origem: ia\|modelo, canais: [{canal, url}], status}`. Reaproveita a pendente; `novo` pede outra versão. `400` se a tarefa não está aberta | M24 |
| `POST /mensagens/{id}/enviar/` `{canal: whatsapp\|email\|teams, texto, lembrar?}` | **Não envia nada**: registra a resposta (aceita ou editada), a cobrança e, com `lembrar`, a próxima em 2 dias; devolve `{link}` para abrir o app. `400` com texto vazio, canal sem contato ou mensagem já respondida | M24 |
| `GET /expectativas-em-risco/` | Entregas "depende de mim" em risco: `[{vinculo, tarefa, titulo, pessoa, pessoa_nome, prazo, folga}]` | D01 |

## Revisão semanal guiada

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET /revisao-semanal/` `?passo=N` | A revisão desta semana (criada se preciso): `{id, data, passo, concluida, passos: [{indice, chave, titulo}], atual}`. `atual` = `{indice, total, chave, titulo, vazio, perguntas: [{chave, texto, opcoes: [{valor, rotulo}], aceita_texto}], respondidas, concluida}`. Com `passo`, mostra e salva aquele passo. `400` fora de 1 a 5 | M26 |
| `POST /revisao-semanal/responder/` `{chave, opcao, texto?}` | Aplica só o que o chip escolhido diz: pausar ou concluir o projeto, pausar a rotina, desligar a espera ("já recebi"), redigir a cobrança (sem enviar) ou mandar o texto para a caixa de entrada. Devolve `{chave, passo, pergunta, opcao, resposta, texto, efeito, alvo}`. `400` se a pergunta não está aberta, se a opção não é dela ou se a revisão já foi concluída | M26 |
| `POST /revisao-semanal/concluir/` | Marca a revisão da semana como feita e devolve o mesmo formato do `GET` | M26 |

## Notificações

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET /notificacoes/` | `{nao_lidas, results: [{id, tipo, titulo, texto, url, criada_em, lida_em}]}`, as 50 mais novas primeiro. Tipos: `inicio_bloco`, `expectativa_em_risco`, `revisao_diaria`, `revisao_semanal`, `caixa_entrada` | Central |
| `POST /notificacoes/lidas/` | Marca todas como lidas e devolve `{marcadas}` | Central |

As preferências da M34 ficam em `GET/PATCH /perfil/`: `avisos` (`{tipo: bool}`; um tipo que falta conta como ligado), `nao_perturbe_foco` e `limite_avisos_dia` (de 1 a 20).

## Finanças da casa

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET /financas/households/{id}/dashboard/?mes=AAAA-MM` | Início: `total_mes`, `cartoes` (total do mês por cartão), `previsao` (próximas 3 faturas), `por_bloco` (`{essencial, nao_essencial, sem_bloco}` em centavos) e `top_categorias` (até 5, `{categoria_id, nome, bloco, total}`) e `serie` (de 3 meses antes a 6 depois, `[{mes, total_centavos}]`, para o carrossel de meses). Só entram lançamentos que o usuário pode ver. `400` se `mes` não for `AAAA-MM` com mês de 01 a 12; `404` se não for membro do household | Início (em construção) |
| `GET /financas/households/{id}/categorias/` | Categorias do household: `{results: [{id, nome, pai_id, bloco}]}`, na ordem de criação. `404` se não for membro do household | Categorias (API) |
| `POST /financas/households/{id}/categorias/` | Cria categoria `{nome, pai_id?, bloco?}` (`nome` de 1 a 60 caracteres; `pai_id` precisa ser categoria do mesmo household; `bloco` é `essencial`, `nao_essencial` ou vazio). `201` com a categoria; `422` (`application/problem+json`) se o nome, a pai ou o bloco forem inválidos; `404` se não for membro | Categorias (API) |
| `PATCH /financas/households/{id}/categorias/{categoria_id}/` | Troca o bloco da categoria `{bloco}` (`essencial`, `nao_essencial` ou vazio). `200` com a categoria; `422` se o bloco for inválido; `404` se não for membro ou a categoria for de outro household | Categorias (API) |
| `GET /financas/households/{id}/lancamentos/` | Lançamentos que o usuário pode ver, mais recentes primeiro. `404` se não for membro | Sem tela ainda |
| `POST /financas/households/{id}/lancamentos/` | Lança uma compra no cartão da casa (`cartao_id`, `descricao`, `valor_centavos`, `data_compra` `AAAA-MM-DD`, `n_parcelas` padrão 1, `visibilidade` padrão `compartilhado`, `categoria_id?` da mesma casa; cada lançamento devolve `categoria_id`, `null` se vazio). Compra parcelada gera uma linha por parcela, cada uma na fatura do mês. `201` com `results`; `403` se não for titular da conta; `422` se algum campo for inválido; `404` se não for membro | Sem tela ainda |
| `GET /financas/households/{id}/membros/` | Membros da casa: `results` com `id` (vínculo), `nome` e `papel` (`admin` ou `membro`). `404` se não for membro | Início (em construção) |

Valores em centavos inteiros. O contrato completo das finanças está em `financas/openapi.yaml`.

## Seus dados (LGPD)

| Método e rota | O que faz | Tela |
| --- | --- | --- |
| `GET /exportar/` | Tudo o que é do usuário em JSON (perfil, áreas, projetos, rotinas, pessoas, capturas, tarefas com vínculos e eventos, blocos, revisões, sugestões e chamadas de IA, e eventos criados no Prumo), como anexo `prumo-dados-AAAA-MM-DD.json`. Sem senha nem hash de token | M33 |
| `POST /importar/` | Recria no usuário autenticado o que está num `prumo-dados-AAAA-MM-DD.json` (versão 1), com o JSON como corpo. Tudo ou nada: `201` com `{"importados": {chave: quantidade}}`; arquivo inválido, versão diferente ou usuário que já tem dados: `400` com `{"erro": "…"}` e nada é gravado. Áreas de mesmo nome são reaproveitadas | M33 |
| `DELETE /conta/` | Exclui a conta e todos os dados do usuário. Corpo `{"senha": "…"}` com a senha atual: `204`; sem senha ou senha errada, `400` e nada é apagado | M33 |

Os campos de cada resposta estão fixados em `backend/nucleo/contratos.py` e testados em `nucleo/tests/test_contratos.py`; ver [contratos.md](contratos.md).

## CORS (issue #128)

- A API `/api/` responde cabeçalhos CORS apenas para as origens listadas em `DJANGO_CORS_ORIGINS` (separadas por vírgula).
- Origem permitida recebe `Access-Control-Allow-Origin` (com `Vary: Origin`). Preflight `OPTIONS` com `Access-Control-Request-Method` responde `204`.
- Sem a variável, nenhum cabeçalho CORS é enviado. Rotas fora de `/api/` não são afetadas.
