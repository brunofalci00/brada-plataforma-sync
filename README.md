# brada-plataforma-sync

Sync diario **Plataforma Brada (Firestore + Firebase Auth) -> Google Sheets** pra alimentar o dashboard Looker "Funil & Plataforma" da gerencia (Tamyris).

Padrao espelha `brada-hubspot-sync` e `brada-clickup-sync`. Documentacao completa do projeto no vault Obsidian: `01_Projetos/Dashboard_Funil_Plataforma/`.

## O que escreve (Sheet `Brada_Dashboard_Plataforma`)

| Aba | Modo | Conteudo |
|---|---|---|
| `raw_users` | overwrite | 1 linha/usuario (pseudonimizado): cadastro, role, atribuicao UTM, acesso (Auth + `lastLogin`), projetos |
| `raw_projects` | overwrite | 1 linha/projeto: status, expiracao CAC (vigente/expirado/sem_data), budget, ODS/UF |
| `raw_proposals` | overwrite | 1 linha/proposta: status, edital, valor aprovado (R$), datas |
| `snap_diario` | append idempotente | serie historica em formato longo (data, metrica, segmento, valor) |
| `raw_tendencia_diaria` | overwrite | pivot de `snap_diario` (aptos a captar, usuarios ativos, leads reais) em formato largo: tendencia e comparacao de 30 dias da aba Plataforma Brada |
| `meta_sync` | overwrite | ultima execucao, contagens, avisos de schema drift |

Sprint 2 adiciona `raw_funil_automatize` (HubSpot `trabalhado_por=Automatize`) + motor de atribuicao 3 camadas.

## Sprint 3 — AprovAI e SDR Incentivador (scripts separados, mesma Sheet)

| Script | Aba(s) | Fonte | Cron |
|---|---|---|---|
| `sync_aprovai.py` | `AprovAI`, `raw_asaas_aprovai`, `raw_funil_aprovai` | Asaas (cobrancas filtradas por `is_aprovai_transaction`, porta exata da regra do app `iasmartsites/aprovai2`) + Firestore do projeto `aprovai-de156` (`analytics_funnel_events`) + banco do SDR Brada (`modalidade = elaboracao`) | Junto do `sync.py`, mesmo workflow |
| `sync_incentivador.py` | `Incentivador`, `raw_disparo_incentivador`, `raw_hubspot_incentivador` | Banco do SDR Brada (`modalidade = incentivador`): funil por lead, do disparo da Brenda ao card no HubSpot + estagio ATUAL do card ao vivo no HubSpot (`hubspot_incentivador.py`) + pipeline Incentivador inteiro (Automatize x Executivos) | Junto do `sync.py`, mesmo workflow |
| `explorar_disparos.py` | `Brenda` (antes `Explorar disparos`), `base_disparos` | Banco do SDR Brada, as 3 frentes: envios agregados por dia x frente x canal x fonte (sem lead). Filtros na aba (periodo A, periodo B para comparar, frente, canal, fonte, dia/semana) recalculam por formula, sem rodar nada | Junto do `sync.py`, mesmo workflow |
| `custos_ia.py` | `base_custos_ia` + chaves `ia_*` no `dados_resumo` (cartoes e tabela "Custos de IA por produto" na `Visão Geral`) | Cloud Monitoring (so GET, `timeSeries.list`) dos projetos `gen-lang-client-0225656939` (Plataforma), `aprovai-de156` (AprovAI) e `brada-comunidade-c1ba5` (Automatize, a confirmar): tokens por modelo e dia x tabela publica de precos com vigencia. Estimativa em US$, sem cache nem descontos; modelo sem preco confirmado fica com custo vazio e marcado. Cada conta de servico le so o proprio projeto; sem credencial, o projeto sai como "sem leitura" | Junto do `sync.py`, antes da Visao Geral |

Os tres canais do SDR Brada (Automatize) saem do mesmo banco e da mesma leitura,
`sdr_automatize.py`: `modalidade` separa `incentivador`, `elaboracao` e
`aprovado_selfservice` (aptos, funil na aba Plataforma Brada); linhas `backfill-*` ficam fora.
Cada etapa do funil conta o lead que chegou PELO MENOS ate ela, entao o funil nunca sobe.

PII do Asaas (nome/e-mail/CPF do cliente) e usada SO em memoria pra classificar
teste-ou-staff; nunca vira coluna. Identificador publicado e `sync.hash_id`
(sha256[:12]), mesma convencao do resto do repo. `dealname`/`deal_id` do HubSpot
nao entram nessa regra (registro de negocio B2B, nao pessoa fisica).

Rodar local:
```
python sync_aprovai.py --dry-run
python sync_incentivador.py --dry-run
python explorar_disparos.py --dry-run   # so o banco do SDR: imprime fila e resumo de saude, nao abre a planilha
```
Secrets adicionais: `ASAAS_APROVAI_API_KEY` (local: `~/.brada-secrets/asaas-aprovai.env`),
`COMUNIDADE_SA_JSON` (local: `~/.brada-secrets/comunidade-dashboard-sa.json` - conta dashboard-leitura,
reusada pelo Firestore do AprovAI e pelo Google Analytics; a antiga SA dedicada `aprovai-sa.json` nao
e mais usada desde 11/11),
`HUBSPOT_TOKEN` (local: `~/.brada-secrets/hubspot.env`, mesmo token do `brada-hubspot-sync`),
`AUTOMATIZE_SDR_DB_HOST/PORT/NAME/USER/PASSWORD` (local: `~/.brada-secrets/automatize-sdr-brada.env`,
banco so leitura liberado pelo Jean/Automatize em 11/11).

## Painel (`dashboard_painel.py`)

Toda aba do dashboard e um painel: grade de 12 colunas x 100px, cabecalho de uma linha e
componentes que dividem a largura da linha (`Cartao` nativo com comparacao opcional, `Funil` em
barra com "valor · % do topo", `Serie` em coluna/barra/linha/empilhada, `Rosca`, `Tabela` com
faixas, borda e gradiente). Os numeros dos graficos vao para uma aba escondida `dados_<aba>`; cada
sync grava seus KPIs em `dados_resumo` (escondida), que a `Visão Geral` le. Tudo e apagado e
redesenhado a cada rodada. Regra do Bruno (12/11): funil de ponta a ponta com % de conversao,
graficos variados, texto quase zero.

Pegadinhas do Sheets que so aparecem na planilha (nunca no dry-run), todas cobertas e com teste em
`test_dashboard_painel.py`:
- serie com texto e numero misturados some do grafico sem erro;
- grafico sobe e cobre conteudo se a aba nao tem linhas abaixo da ancora;
- cartao nativo com a base em celula VIZINHA do valor funde os dois intervalos e mostra a soma;
- gradiente em coluna constante pinta tudo da cor maxima;
- rotulo da maior barra corta na borda sem folga no eixo;
- `pieChart` nao aceita cor por fatia: a paleta vem do tema da planilha (laranja, definido em 12/11);
- formula em planilha pt-BR usa `;` e `\` dentro de chaves.
- no `TEXT()` o padrao e en-US (`"#,##0"`, `"0.0%"`), mas numero decimal dentro da formula usa virgula;
- `Controles` (celulas de filtro) e a primeira linha do painel: as formulas guardam o endereco fixo delas;
- serie que vem de `SEQUENCE` precisa de linhas vazias reservadas abaixo, senao o espalhamento da `#REF!`;
- funil vivo desenha a barra em % do topo com eixo fixo ate 130%: o maximo muda com o filtro e o rotulo nao corta.
- texto vindo de fonte vai sempre como texto; so `Formula` montada pelo codigo e avaliada.

## PII (inegociavel)

- Serializacao whitelist; `email/name/phone/document/uid` NUNCA saem pra Sheet nem pra log.
- Identificadores publicados sao `sha256(id)[:12]`.
- Guard pre-publicacao varre todas as celulas com regex de e-mail/CPF/CNPJ e **aborta o run** se bater (exit 1 = step vermelho no Actions).
- O futuro join por e-mail HubSpot x Firestore acontece em memoria, nunca na Sheet.

## Rodar local

Secrets locais em `~/.brada-secrets/` (`firebase-sa.json`, `sheets-sa.json`, `plataforma-sync.env` com `SPREADSHEET_ID=...`).

```
python sync.py --dry-run   # le tudo, imprime distribuicoes, nao escreve
python sync.py             # escreve nas 5 abas
```

## GitHub Actions

Cron diario `15 9 * * *` (06:15 BRT) + `workflow_dispatch` manual.

Secrets do repo (Settings -> Secrets and variables -> Actions):

| Secret | Valor |
|---|---|
| `FIREBASE_SERVICE_ACCOUNT_JSON` | conteudo de `~/.brada-secrets/firebase-sa.json` |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | conteudo de `~/.brada-secrets/sheets-sa.json` |
| `SPREADSHEET_ID` | id da Sheet `Brada_Dashboard_Plataforma` |

## Gotchas

- Firestore: database NOMEADO `ai-studio-93e1b1b8-...` (o `(default)` existe e esta VAZIO).
- `projects.createdAt` e STRING; `users.createdAt` e Timestamp — `to_date()` cobre os dois.
- Datas truncadas em America/Sao_Paulo (BRT) antes de virar `AAAA-MM-DD`.
- Acesso = o MAIS RECENTE entre o `lastLogin` do doc em `users` e o `lastSignInTimestamp` do Firebase Auth (`sync.load_login_index`). O Auth sozinho so registra LOGIN, entao quem volta com a sessao viva congela nele: em 08/09/2026 isso dava 21 pessoas como paradas ha 30+ dias tendo acessado dentro da janela, e o `ativo_30d` da planilha marcava 49 em vez de 70.
- `snap_diario` e a UNICA fonte de serie historica (Firestore so tem estado atual): rodar manual 1x/dia ate o cron subir.
- Banco do SDR: `cadastro_em` e `card_hubspot_em` so contam quando caem no dia do envio ou depois. Em 13/11, 3 dos 4 "cadastros" da elaboracao e 5 dos 52 dos aprovados eram de quem ja tinha conta antes do e-mail.
- Funil do site do AprovAI: `lead_captured` com CPF preenchido e invalido e teste e nao conta (o unico lead ate 13/11 tinha CPF 1234567890).
- Filtros por aba: `painel_filtros.py` (motor) — NAO confundir com `filtros.py`, que e das reguas de e-mail. Cada aba com filtro publica uma `base_<aba>` escondida (dia + dimensoes + etapas, sem PII) ANTES do painel; o painel abre com `dp.Controles` e os blocos vivos sao SUMIFS sobre a base. Funil de SDR conta o lead uma vez, na data do 1o disparo; cadastro/card/reuniao sao o estado de hoje desse lead. Bloco "foto de hoje" nao filtra e diz isso no titulo.
- Agenda do Incentivador: clique em agendar NAO e agendamento. Ate 15 min depois do envio quem abre o link e o robo de seguranca do e-mail corporativo (11/12: 168 de 169 visitas desde 01/10). O funil da agenda separa clique (com robo), visita fora da janela de 15 min (`dados.agenda_visitas`, mesmo corte da regra `agenda_sinal_real` da Automatize), pedido de horario e comparecimento; reuniao continua vindo do HubSpot. No funil principal, "Responderam ou clicaram (sem robo)" = resposta, clique mais de 15 min depois do envio, visita real ou reuniao (11/12: 234 dos 237 envios com clique eram o robo).
- `plano_disparo.status = enviado_n8n` nao e envio nem fila: no WhatsApp e numero que o n8n descartou por nao ter WhatsApp; no e-mail (19 a 22/11) a vaga voltou ao plano. O envio real esta so em `dados.envios`.
- Alertas de saude da Visao Geral: Brenda por frente E canal (todo canal que ja mandou algo; parado ha 30+ dias segue como Agir, nao some), e-mail devolvido acima de 5% em 7 dias, vagas de WhatsApp gastas com numero sem WhatsApp, executivo ativo na agenda sem usuario ativo no HubSpot (casa pelo e-mail em memoria; sem e-mail, pelo primeiro nome) e e-mail de prospeccao da Primeira Fila falhando.
