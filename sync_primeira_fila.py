"""Sync Primeira Fila (banco da Automatize, so leitura) -> aba "Primeira Fila".

Fonte: Postgres do Supabase da Primeira Fila, usuario `leitura_dados`, esquema
`dados` (visoes liberadas pela Automatize). So agregados saem daqui: nenhuma
linha com nome, e-mail, telefone ou documento vai para a Sheet.

Credenciais: PF_DB_HOST / PF_DB_USER / PF_DB_PASSWORD no ambiente (CI); local,
cai no arquivo ~/.brada-secrets/automatize-primeira-fila-dados.env.
"""

import argparse
import datetime
import os

import sync
import dashboard_painel as dp
import painel_filtros as fl
import pf_cruzamentos
import pf_produtor
import pf_cupons
import pf_meta_ads
import pf_origem
import web_visitas

SECRETS_FILE = os.path.expanduser("~/.brada-secrets/automatize-primeira-fila-dados.env")

HEADER_DIARIO = ["dia", "cliques_anuncios", "reservas_criadas", "perfis_criados", "leads_hunter_captados"]

# Perfis de teste e da equipe (Automatize, Brada, contas da plataforma), confirmados
# pelo Bruno em 09/11. Saem do painel junto com os espacos, reservas, cliques e conversas
# ligados a eles. Trocar por um campo no banco quando a Automatize criar.
PERFIS_TESTE = [
    "78434337-1c2b-4e75-a372-b523d9158b02",
    "3253aaad-f4a4-4113-9eac-23761586fb02",
    "3d086ae1-a362-4fad-8e41-726c9188c80b",
    "750902c6-fd8c-4621-ac65-8d37cee95fc6",
    "39aefb58-44f1-4c41-95e4-ef0e71b3552b",
    "b1948061-dfaf-4a46-9e33-78e18280d74a",
    "be837816-3b3f-4397-ac81-720bb25ef156",
    "bb56adda-030b-47a8-98d4-03da5936420d",
    "a0322f67-213d-4527-ac67-8805aae243c0",
    "cfcc07b5-a05d-43e1-9b0c-cffbd2a88919",
    "6d936fac-3bb4-47dd-a485-c1367a8486c4",
    "c01d2718-3124-4aac-9f8e-3cdcb74527be",
    "1eb9c0d9-7467-45b7-968f-02b192433b21",
    "9a639948-96be-48fb-b0ad-1e3c3dbef83c",  # teste criado em 19/11 com 1 espaco no guia (auditoria de 24/11)
    "f1066b49-8d0c-412a-86d1-5027447e428d",  # "QA Teste Primeira Fila (nao reservar)": 2 espacos pausados, 2 reservas de teste (25/11)
    "4886145d-822c-4045-8145-a5a98387dbe0",  # conta de teste do Gui (campanha da Meta, 25/11): espaco PF-2026-2798 no guia
    "6f1c2058-55cf-4709-8c5c-587c2bc89c72",  # teste do Gui pelo Google, link com fbclid de teste (08/12)
    "f1433f67-e96a-43b2-8239-1ea2d17c0be3",  # teste do Gui por e-mail, link com fbclid de teste (08/12)
    "e0eb9776-a377-48a0-a74a-8e76925df8e7",  # teste do Gui com o e-mail de marketing da Brada (08/12; Gui confirmou em 09/12)
    "7a5b23b5-7fcb-493d-a02e-acbd313b25b2",  # teste2 do Gui, prova do token da Meta na Vercel (08/12)
    "ed626625-1d1a-42c7-8ec1-686180e7682b",  # outra conta de teste do Gui (08/12)
]


# CTEs reutilizadas: o que e real = fora da lista de teste. `no_guia` = espacos que o site mostra no guia hoje, pelo
# criterio unico de pf_origem.GUIA (a aba inteira usa o mesmo). Parametros: PARAMS.
BASE = """
    with teste as (select unnest(%(teste)s::uuid[]) id),
    espacos_reais as (select * from dados.espacos where owner_id not in (select id from teste)),
    no_guia as (select e.* from espacos_reais e where """ + pf_origem.GUIA + """),
    perfis_reais as (select * from dados.perfis where id not in (select id from teste)),
    reservas_reais as (
        select r.* from dados.reservas r join espacos_reais e on e.id = r.venue_id
        where r.guest_id is null or r.guest_id not in (select id from teste)),
    cliques_reais as (
        select c.* from dados.cliques_anuncios c join espacos_reais e on e.protocol = c.venue_protocol),
    conversas_reais as (
        select c.* from dados.chat_conversas c join espacos_reais e on e.id = c.venue_id
        where c.guest_id is null or c.guest_id not in (select id from teste))
"""
PARAMS = {"teste": PERFIS_TESTE, "ocultos": pf_origem.OCULTOS_NO_SITE}

# Cada consulta devolve UMA linha com os numeros do bloco. Ordem das colunas = chaves.
CONSULTAS = {
    # Em revisao = fora do guia e ainda na checagem ou esperando aprovacao; o resto fora do guia e sem foto, pausado,
    # oculto, fora da busca, suspenso pela equipe, reprovado ou de dono bloqueado. As tres fatias nao se cruzam.
    "espacos": ("""
        select count(*),
               (select count(*) from no_guia),
               count(*) filter (where id not in (select id from no_guia)
                                and (revisao_status is distinct from 'publicado' or aprovacao = 'pendente'))
        from espacos_reais""",
        ["cadastrados", "no_ar", "em_revisao"]),
    # Anfitriao = conta com pelo menos 1 espaco (decisao do Bruno, 11/12); planos contados so entre eles.
    "anfitrioes": ("""
        select count(*) filter (where com_espaco),
               count(*) filter (where com_espaco and plano = 'rede'),
               count(*) filter (where com_espaco and plano = 'basico'),
               (select count(*) from dados.contas_recebimento where status = 'ativa'
                and owner_id not in (select id from teste)),
               count(*)
        from (select p.plano, exists (select 1 from espacos_reais e where e.owner_id = p.id) com_espaco
                from perfis_reais p) p""",
        ["com_espaco", "plano_rede", "plano_basico", "contas_recebimento", "contas"]),
    "procura": ("""
        select (select count(*) from cliques_reais),
               (select count(*) from cliques_reais where (clicked_at at time zone 'America/Sao_Paulo')::date
                   >= greatest((now() at time zone 'America/Sao_Paulo')::date - 29, date '2026-11-17')),
               (select count(*) from conversas_reais),
               (select count(*) from reservas_reais),
               (select count(*) from conversas_reais where (criada_em at time zone 'America/Sao_Paulo')::date
                   >= greatest((now() at time zone 'America/Sao_Paulo')::date - 29, date '2026-11-17'))""",
        ["cliques_total", "cliques_30d", "conversas", "pedidos_reserva", "conversas_30d"]),
    "reservas": ("""
        select count(*) filter (where pagamento_status = 'pago' and status <> 'cancelada'),
               coalesce(sum(valor_total) filter (where pagamento_status = 'pago' and status <> 'cancelada'), 0),
               coalesce(sum(comissao) filter (where pagamento_status = 'pago' and status <> 'cancelada'), 0),
               count(*) filter (where status in ('cancelada', 'expirada')),
               coalesce(sum(comissao) filter (where pagamento_status = 'pago' and status <> 'cancelada'
                   and pago_em >= date_trunc('month', now() at time zone 'America/Sao_Paulo') at time zone 'America/Sao_Paulo'), 0)
        from reservas_reais""",
        ["pagas", "valor_pago", "comissao", "canceladas_expiradas", "comissao_mes"]),
    "hunter": ("""
        select count(*),
               count(*) filter (where disparado_em is not null),
               (select count(distinct lead_id) from dados.hunter_envios where respondeu_em is not null),
               count(*) filter (where cadastrado_em is not null)
        from dados.hunter_leads""",
        ["captados", "abordados", "responderam", "cadastraram"]),
}

CONSULTA_DIARIO = BASE + """
    , dias as (
        select (clicked_at at time zone 'America/Sao_Paulo')::date d, 'c' k from cliques_reais
        union all select (created_at at time zone 'America/Sao_Paulo')::date, 'r' from reservas_reais
        union all select (created_at at time zone 'America/Sao_Paulo')::date, 'p' from perfis_reais
        union all select (created_at at time zone 'America/Sao_Paulo')::date, 'h' from dados.hunter_leads)
    select d, count(*) filter (where k = 'c'), count(*) filter (where k = 'r'),
           count(*) filter (where k = 'p'), count(*) filter (where k = 'h')
    from dias group by d order by d"""


TZ = "America/Sao_Paulo"

# Um registro por espaco, na data do 1o contato (ou da captacao, se ainda nao foi abordado); etapas = estado
# de hoje. Datar pela captacao punha no periodo espacos captados num lote e abordados semanas depois.
CONSULTA_HUNTER = f"""
    select (coalesce((select min(e.enviado_em) from dados.hunter_envios e where e.lead_id = l.id),
                     l.disparado_em, l.created_at) at time zone '{TZ}')::date, l.cidade, l.categoria,
           (select e.canal from dados.hunter_envios e where e.lead_id = l.id order by e.enviado_em limit 1),
           l.disparado_em is not null or exists (select 1 from dados.hunter_envios e where e.lead_id = l.id),
           exists (select 1 from dados.hunter_envios e where e.lead_id = l.id and e.respondeu_em is not null),
           l.link_enviado_em is not null
             or exists (select 1 from dados.hunter_envios e where e.lead_id = l.id and e.link_enviado_em is not null),
           l.link_clicado_em is not null or coalesce(l.link_cliques, 0) > 0
             or exists (select 1 from dados.hunter_envios e where e.lead_id = l.id and e.link_clicado_em is not null),
           l.cadastrado_em is not null
             or exists (select 1 from dados.hunter_envios e where e.lead_id = l.id and e.cadastrado_em is not null)
    from dados.hunter_leads l"""

# Demanda: cada etapa conta na data em que aconteceu, com a cidade do espaco.
CONSULTA_DEMANDA = BASE + f"""
    select (c.clicked_at at time zone '{TZ}')::date, e.cidade, 'cliques' from cliques_reais c
      join espacos_reais e on e.protocol = c.venue_protocol
      where (c.clicked_at at time zone '{TZ}')::date >= date '2026-11-17'  -- contagem nova (1 por pessoa/espaco/dia)
    union all select (c.criada_em at time zone '{TZ}')::date, e.cidade, 'conversas' from conversas_reais c
      join espacos_reais e on e.id = c.venue_id
    union all select (r.created_at at time zone '{TZ}')::date, e.cidade, 'pedidos' from reservas_reais r
      join espacos_reais e on e.id = r.venue_id
    union all select (r.pago_em at time zone '{TZ}')::date, e.cidade, 'pagas' from reservas_reais r
      join espacos_reais e on e.id = r.venue_id
      where r.pagamento_status = 'pago' and r.status <> 'cancelada' and r.pago_em is not null"""

# Lado anfitriao da jornada: conta criada, espaco cadastrado e espaco no guia (estado de hoje, na data do cadastro).
CONSULTA_ANFITRIAO = BASE + f"""
    select (created_at at time zone '{TZ}')::date, null, 'contas' from perfis_reais
    union all select (min(created_at) at time zone '{TZ}')::date, min(cidade), 'espacos' from espacos_reais
      group by owner_id
    union all select (min(created_at) at time zone '{TZ}')::date, min(cidade), 'no_guia' from no_guia
      group by owner_id"""

ABA = "Primeira Fila"
BASE_HUNTER = fl.Base("base_pf_hunter", [("cidade", "Cidade", fl.TODAS), ("categoria", "Categoria", fl.TODAS),
                                         ("canal", "Canal", fl.TODOS)], [
    ("captados", "Captados"), ("abordados", "Abordados"), ("responderam", "Responderam"),
    ("link", "Link enviado"), ("clicou", "Clicaram no link"), ("cadastrou", "Cadastraram")])
# Resposta fica fora do funil: e paralela ao link (a abertura ja leva o link), nao uma etapa antes dele.
FUNIL_HUNTER = [("Espacos captados", "captados"), ("Abordados", "abordados"), ("Link enviado", "link"),
                ("Clicaram no link", "clicou"), ("Cadastraram", "cadastrou")]
BASE_DEMANDA = fl.Base("base_pf_demanda", [("cidade", "Cidade", fl.TODAS)], [
    ("cliques", "Cliques nos espacos"), ("conversas", "Conversas"), ("pedidos", "Pedidos de reserva"),
    ("pagas", "Reservas pagas")])
FUNIL_DEMANDA = [("Cliques nos espacos do guia", "cliques"), ("Conversas no chat", "conversas"),
                 ("Pedidos de reserva", "pedidos"), ("Reservas pagas", "pagas")]
# Jornada ponta a ponta: visitas e paginas vem do GA4 (sem cidade), o resto do banco.
BASE_JORNADA = fl.Base("base_pf_jornada", [("cidade", "Cidade", fl.TODAS)], [
    ("visitas", "Visitas ao site"), ("pag_espaco", "Sessoes em pagina de espaco"),
    ("pag_cadastro", "Sessoes no criar conta"), ("contas", "Contas criadas"),
    ("espacos", "Anfitrioes com espaco"), ("no_guia", "Anfitrioes no guia hoje"), ("cliques", "Cliques nos espacos"),
    ("conversas", "Conversas"), ("pedidos", "Pedidos de reserva"), ("pagas", "Reservas pagas")])
JORNADA_ANFITRIAO = [("Visitas ao site", "visitas"), ("Viram pagina de espaco", "pag_espaco"),
                     ("Abriram o criar conta", "pag_cadastro"), ("Contas criadas", "contas"),
                     ("Cadastraram um espaco", "espacos"), ("Tem espaco no guia hoje", "no_guia")]
JORNADA_PRODUTOR = [("Visitas ao site", "visitas"), ("Viram pagina de espaco", "pag_espaco"),
                    ("Conversas no chat", "conversas"),
                    ("Pedidos de reserva", "pedidos"), ("Reservas pagas", "pagas")]
# Em 16/11 o clique em anuncio passou a contar 1 por navegador, por espaco, por dia: a serie cai por metodo.
MUDANCA_CLIQUES = "16/11"
CANAIS = {"whatsapp": "WhatsApp", "email": "E-mail", "e-mail": "E-mail", "instagram": "Instagram"}


SEM_CONTATO = "Ainda sem contato"  # captado pelo Hunter, nenhuma mensagem enviada: nao e um canal (25/11)


def _canal(c):
    if not c:
        return SEM_CONTATO
    return CANAIS.get(str(c).strip().lower(), str(c).strip().capitalize())


def _etapas(abordado, respondeu, link, clicou, cadastrou):
    """Cumulativas de tras para frente: quem cadastrou tambem clicou, recebeu link e foi abordado.
    Resposta so conta quando registrada: o link sai sem resposta (abertura com link), entao nao a prova."""
    clicou = clicou or cadastrou
    link = link or clicou
    abordado = abordado or respondeu or link
    return {"captados": 1, "abordados": abordado, "responderam": respondeu, "link": link,
            "clicou": clicou, "cadastrou": cadastrou}


def linhas_hunter(registros):
    """registros: (dia, cidade, categoria, canal, abordado, respondeu, link, clicou, cadastrou)."""
    return BASE_HUNTER.agregar(
        (dia, {"cidade": cidade or "sem cidade", "categoria": categoria or "sem categoria", "canal": _canal(canal)},
         _etapas(*marcas)) for dia, cidade, categoria, canal, *marcas in registros)


def linhas_demanda(registros):
    return BASE_DEMANDA.agregar((dia, {"cidade": cidade or "sem cidade"}, {etapa: 1})
                                for dia, cidade, etapa in registros)


def _total(linhas, base, etapa):
    i = base.cabecalho.index(dict(base.etapas)[etapa])
    return sum(l[i] for l in linhas)


def etapa_pagina(caminho):
    """Classifica a pagina do GA4 numa etapa da jornada (None = fora)."""
    base, _, query = caminho.partition("?")
    if base.startswith("/espacos/PF-"):
        return "pag_espaco"
    if base == "/conta" and "aba=criar" in query:
        return "pag_cadastro"
    return None


def linhas_jornada(anfitriao, demanda, web):
    """anfitriao/demanda: (dia, cidade, etapa) do banco; web: dados do web_visitas (pode faltar)."""
    regs = [(dia, {"cidade": cidade or "sem cidade"}, {etapa: 1}) for dia, cidade, etapa in list(anfitriao) + list(demanda)]
    web = web or {}
    regs += [(dia, {"cidade": "sem cidade"}, {"visitas": m[0]}) for dia, _, m in web.get("ga", [])]
    for dia, caminho, sessoes in web.get("paginas", []):
        etapa = etapa_pagina(caminho)
        if etapa:
            regs.append((dia, {"cidade": "sem cidade"}, {etapa: sessoes}))
    inicio = web_visitas.PRODUTOS["pf"]["desde"]
    return BASE_JORNADA.agregar(r for r in regs if r[0] and r[0] >= inicio)


def _credenciais():
    env = {
        "host": os.environ.get("PF_DB_HOST"),
        "user": os.environ.get("PF_DB_USER"),
        "password": os.environ.get("PF_DB_PASSWORD"),
    }
    if all(env.values()):
        return env
    if not os.path.exists(SECRETS_FILE):
        raise SystemExit("Credenciais do banco da Primeira Fila nao encontradas (PF_DB_* ou arquivo local).")
    arq = {}
    with open(SECRETS_FILE, encoding="utf-8") as f:
        for linha in f:
            if "=" in linha and not linha.lstrip().startswith("#"):
                k, v = linha.split("=", 1)
                arq[k.strip()] = v.strip()
    return {
        "host": arq.get("AUTOMATIZE_PF_DB_HOST"),
        "user": arq.get("AUTOMATIZE_PF_DB_USER"),
        "password": arq.get("AUTOMATIZE_PF_DB_PASSWORD"),
    }


def conectar():
    import psycopg2
    cred = _credenciais()
    conn = psycopg2.connect(host=cred["host"], port=5432, dbname="postgres", user=cred["user"],
                            password=cred["password"], sslmode="require", connect_timeout=20)
    conn.set_session(readonly=True, autocommit=True)
    return conn


def _num(v):
    return float(v) if v is not None and not isinstance(v, int) else (v or 0)


def coletar(conn):
    cur = conn.cursor()
    dados = {}
    for bloco, (sql, chaves) in CONSULTAS.items():
        cur.execute(BASE + sql, PARAMS)
        dados[bloco] = dict(zip(chaves, (_num(v) for v in cur.fetchone())))
    cur.execute(CONSULTA_DIARIO, PARAMS)
    dados["diario"] = [[d.isoformat(), *row] for d, *row in cur.fetchall()]
    cur.execute(CONSULTA_HUNTER)
    dados["hunter_linhas"] = cur.fetchall()
    cur.execute(CONSULTA_DEMANDA, PARAMS)
    dados["demanda_linhas"] = cur.fetchall()
    cur.execute(CONSULTA_ANFITRIAO, PARAMS)
    dados["anfitriao_linhas"] = cur.fetchall()
    cur.execute(BASE + pf_cruzamentos.CONSULTA_OFERTA, PARAMS)
    dados["oferta_local"] = cur.fetchall()
    dados.update(pf_produtor.coletar(cur))
    dados["cupons"] = pf_cupons.coletar(cur, BASE, PARAMS)
    dados["origem"] = pf_origem.coletar(cur, BASE, PARAMS)
    cur.execute(BASE + "select name, concat_ws(' ', endereco, bairro, cidade) from espacos_reais where revisao_status = 'publicado'",
                PARAMS)
    dados["espacos_nomes"] = cur.fetchall()
    return dados


def por_semana(diario, hoje, colunas, n=10):
    """Soma colunas do diario (dia ISO na coluna 0) por semana, segunda a domingo."""
    ini = hoje - datetime.timedelta(days=hoje.weekday())
    semanas = [ini - datetime.timedelta(weeks=i) for i in range(n - 1, -1, -1)]
    cont = {s: [0] * len(colunas) for s in semanas}
    for linha in diario:
        d = datetime.date.fromisoformat(linha[0])
        s = d - datetime.timedelta(days=d.weekday())
        if s in cont:
            for i, c in enumerate(colunas):
                cont[s][i] += linha[c] or 0
    return [[s.strftime("%d/%m"), *v] for s, v in cont.items()]


def montar_painel(dados, agora, web=None, meta=None):
    """Filtros no topo (periodo A/B, cidade, categoria, canal); anfitriao (Hunter) e demanda vivos;
    produtor (SALIC) e e-mail por copy; depois a foto de hoje (espacos, planos, totais)."""
    e, a, p, r = (dados[k] for k in ("espacos", "anfitrioes", "procura", "reservas"))
    hoje = agora.date()
    hl = linhas_hunter(dados.get("hunter_linhas", []))
    dl = linhas_demanda(dados.get("demanda_linhas", []))
    cidades = list(dict.fromkeys(BASE_HUNTER.opcoes(hl, "cidade") + BASE_DEMANDA.opcoes(dl, "cidade"))) or ["sem cidade"]
    canais = BASE_HUNTER.opcoes(hl, "canal") or [SEM_CONTATO]
    ol = pf_origem.linhas(dados.get("origem", []))
    ctl = fl.controles(ABA, hoje, [fl.campo_lista("cidade", "Cidade", cidades, span=2),
                                   fl.campo_lista("categoria", "Categoria do espaco",
                                                  BASE_HUNTER.opcoes(hl, "categoria"), span=2),
                                   fl.campo_lista("canal", "Canal", canais, todos=fl.TODOS)]
                       + ([pf_origem.campo(ol)] if ol else []))
    jl = linhas_jornada(dados.get("anfitriao_linhas", []), dados.get("demanda_linhas", []), web)
    fh, fd, fj = fl.Filtros(ctl, BASE_HUNTER), fl.Filtros(ctl, BASE_DEMANDA), fl.Filtros(ctl, BASE_JORNADA)
    painel = dp.Painel(ABA, "Primeira Fila · do espaco captado a reserva paga",
                       f"Atualizado {agora.strftime('%d/%m/%Y %H:%M')} · banco da Primeira Fila"
                       f" · sem os {len(PERFIS_TESTE)} perfis de teste e da equipe · cliques so desde 17/11 (1 por pessoa,"
                       f" espaco e dia) · mude as células claras abaixo · {pf_origem.AVISO_FILTRO}")
    painel.linha(ctl)
    painel.linha(fl.CartaoVivo("Visitas ao site (desde 17/11)", fj.soma_p("visitas", "A"), fj.soma_p("visitas", "B")),
                 fl.CartaoVivo("Cliques nos espacos", fd.soma_p("cliques", "A"), fd.soma_p("cliques", "B")),
                 fl.CartaoVivo("Espacos prospectados", fh.soma_p("captados", "A"), fh.soma_p("captados", "B")),
                 fl.CartaoVivo("Reservas pagas", fd.soma_p("pagas", "A"), fd.soma_p("pagas", "B")))
    painel.linha(dp.Cartao("Espacos no ar (hoje)", e["no_ar"]), dp.Cartao("Anfitrioes com espaco (hoje)", a["com_espaco"]),
                 dp.Cartao("Reservas pagas (desde o lancamento)", r["pagas"]),
                 dp.Cartao("Valor pago (desde o lancamento)", r["valor_pago"], dp.FMT_BRL))
    painel.linha(fl.FunilVivo("Quem quer anunciar (anfitriao): do criar conta ao guia (periodo A)", fj,
                              JORNADA_ANFITRIAO[2:], altura=360,
                              subtitulo="Pessoas, nao espacos · desde 17/11 · so com Cidade = Todas"),
                 fl.FunilVivo("Quem quer reservar (produtor): do clique no espaco a reserva paga (periodo A)", fd,
                              FUNIL_DEMANDA, altura=360,
                              subtitulo="Cada etapa na data em que aconteceu · so o filtro de cidade vale aqui"))
    painel.linha(fl.comparacao_ab("Reservas: periodo A contra periodo B", fd, FUNIL_DEMANDA))
    painel.linha(fl.FunilVivo("Anfitriao: prospeccao de espacos, do contato ao cadastro (periodo A)", fh, FUNIL_HUNTER,
                              altura=360, subtitulo="Prospeccao automatica da Automatize · espaco na data do 1o contato"
                                                    " (ou da captacao, se ainda nao abordado) · etapas = estado de hoje"),
                 fl.evolucao("Cliques nos espacos do guia no periodo A", fd, "cliques", "cidade", cidades[:6],
                             subtitulo="Por dia ou semana, empilhado pelas 6 cidades com mais volume"))
    pf_origem.blocos(painel, ctl, ol, dados.get("origem", []))
    ml = pf_meta_ads.linhas(meta) if meta else []
    pf_meta_ads.blocos(painel, ctl, ml, pf_origem.cartao_clique(ctl) if ol else None)
    pl, resumo_produtor = pf_produtor.blocos(painel, ctl, dados)
    pf_cruzamentos.blocos(painel, fh, [c for c in canais if c != SEM_CONTATO] or canais[:1],
                          dados.get("oferta_local", []), (web or {}).get("consultas", []))
    pf_cupons.blocos(painel, dados.get("cupons", []), hoje)
    painel.linha(dp.Rosca("Espacos cadastrados (foto de hoje)", [
                     ("No guia", e["no_ar"]), ("Em revisao", e["em_revisao"]),
                     ("Fora do guia", e["cadastrados"] - e["no_ar"] - e["em_revisao"])],
                          subtitulo="Fora do guia = sem foto, pausado, oculto, fora da busca, suspenso, reprovado ou"
                                    " dono bloqueado"),
                 dp.Rosca("Anfitrioes com espaco por plano (foto de hoje)", [
                     ("Rede", a["plano_rede"]), ("Basico", a["plano_basico"]),
                     ("Sem plano", a["com_espaco"] - a["plano_rede"] - a["plano_basico"])]))
    resumo = {"pf_espacos_no_ar": e["no_ar"], "pf_cliques_30d": p["cliques_30d"],
              "pf_conversas_30d": p.get("conversas_30d", 0), "pf_cliques_total": p["cliques_total"],
              "pf_pedidos": p["pedidos_reserva"], "pf_reservas_pagas": r["pagas"], "pf_valor_pago": r["valor_pago"],
              "pf_comissao_mes": r["comissao_mes"],
              "pf_anfitrioes": a["com_espaco"], "pf_contas": a.get("contas", 0),
              "pf_jornada_visitas": _total(jl, BASE_JORNADA, "visitas"),
              "pf_jornada_pag_espaco": _total(jl, BASE_JORNADA, "pag_espaco"), **resumo_produtor}
    if ml:
        resumo.update(pf_meta_ads.resumo(ml))
    extras = []
    if web is not None:
        web_visitas.blocos(painel, ctl, "pf", web)
        extras = web_visitas.linhas_bases("pf", web)
    bases = [(BASE_HUNTER, hl), (BASE_DEMANDA, dl), (BASE_JORNADA, jl), (pf_produtor.BASE, pl)]
    if ml:
        bases.append((pf_meta_ads.BASE, ml))
    if ol:
        bases.append((pf_origem.BASE, ol))
    return painel, resumo, bases + extras


def main():
    ap = argparse.ArgumentParser(description="Sync Primeira Fila -> Sheets")
    ap.add_argument("--dry-run", action="store_true", help="le tudo, imprime, nao escreve")
    args = ap.parse_args()

    now = datetime.datetime.now(sync.BRT)
    print("Puxando banco da Primeira Fila (esquema dados, so leitura)...")
    conn = conectar()
    try:
        dados = coletar(conn)
    finally:
        conn.close()

    tabs = {"raw_primeira_fila_diario": (HEADER_DIARIO, dados["diario"])}
    sync.pii_guard(tabs)
    nomes = web_visitas.nomes_de_espaco(dados.get("espacos_nomes", []))
    painel, resumo, bases = montar_painel(dados, now, web_visitas.coletar("pf", now.date(), nomes=nomes),
                                          pf_meta_ads.coletar(now.date()))

    if args.dry_run:
        print("  resumo:", resumo)
        print(f"  raw_primeira_fila_diario: {len(dados['diario'])} dias")
        return

    gc = sync.get_sheets_client()
    sh = gc.open_by_key(sync.SPREADSHEET_ID)
    sync.write_overwrite(sh, "raw_primeira_fila_diario", HEADER_DIARIO, dados["diario"])
    svc = sync.build_sheets_service()
    for base, linhas in bases:
        base.publicar(sh, svc, sync.SPREADSHEET_ID, linhas)
    painel.publicar(sh, svc, sync.SPREADSHEET_ID)
    dp.gravar_resumo(sh, svc, sync.SPREADSHEET_ID, resumo, now)
    print("Primeira Fila: aba e raw atualizados.")


if __name__ == "__main__":
    main()
