"""Anfitrioes da Primeira Fila por origem: em que passo param os que vieram da campanha (pedido do Bruno, 07/12).

Os 8 passos sao os da aba Anfitrioes da area da equipe da PF (lib/servidor/comercial.ts): conta, espaco, fotos, preco,
datas na agenda, CPF ou CNPJ, Pix ou conta, anuncio no guia. Mais o e-mail confirmado (quem nao confirma nunca entra)
e o pedido de cliente (conversa ou reserva num espaco da conta), que e o que vem depois.

Origem: dados.origem_contas (view de 07/12 sobre auth.users, so utm e se veio de clique em anuncio). A PF grava a
origem desde 19/11; conta mais antiga sai como "Sem utm". Cada conta entra na data em que foi criada, com o estado de
hoje, entao o periodo A/B do topo escolhe as contas pela data de entrada.

Anuncio no guia = mesmo criterio do site (lib/venues.ts): com foto, nao pausado, nao oculto pela checagem, fora do
periodo sem busca, aprovado (aprovacao nula = anuncio de antes da regra de 01/12), nao suspenso pela equipe, dono sem
bloqueio e fora da lista de ocultos do site. `GUIA` e o unico lugar desse criterio: vira o CTE `no_guia` da BASE do sync
e vale para a aba toda. A view dados.espacos nao expoe `venues.suspenso_equipe`; o historico dados.revisoes_anuncios
expoe (lib/servidor/suspensao.ts): suspenso = tem 'suspenso_equipe' sem 'liberado_equipe' depois ('corrigido_anfitriao'
nao devolve ao guia, so a liberacao da equipe).

Regra unica de origem (decisao do Bruno, 11/12): origem = link usado no cadastro (ultimo toque, o utm gravado na conta).
O Hunter entra tambem como toque de apoio, contado a parte: conta que o Hunter marcou como cadastrada (pelo link ou pelo
celular) e que ele abordou antes de a conta nascer. A ligacao lead x conta e pelo e-mail do marco de cadastro, dentro da
consulta: o e-mail nunca sai do banco. Anfitriao = conta com pelo menos 1 espaco; sem espaco, a conta e "iniciou como
anfitriao" ou "so reserva" (aceitou so os termos de hospede, ou reservou).

Nada de dado pessoal: a conta sai pelos 8 primeiros caracteres do id e os espacos pelo protocolo.
"""

import painel_filtros as fl
import dashboard_painel as dp

TZ = "America/Sao_Paulo"
OCULTOS_NO_SITE = ["PF-2026-6227", "PF-2026-8680"]  # content/site.ts ocultarEspacos (PF, 07/12)
META = {"meta", "facebook", "fb"}
SEM_UTM = "Sem utm"
CLIQUE_META = "Anuncio da Meta (clique)"
# utm meta sem fbclid = link do funil comercial (Gui, 07/12); utm comercial = link da Kim. Um rotulo so (11/12).
LINK_COMERCIAL = "Link do comercial (cupom LEAD)"
HUNTER_WHATSAPP, HUNTER_EMAIL = "Hunter (WhatsApp)", "Hunter (e-mail)"  # link do Hunter: utm_medium=disparo
# E-mail aos produtores (SALIC) usa a mesma utm do Hunter; so a campanha separa (lib/email-prospeccao.ts da PF).
CAMPANHA_PRODUTOR, PROSPECCAO_PRODUTOR = "salic_produtor", "Prospeccao de produtores (e-mail)"
# Pedro (08/12) achou que o filtro mexia nos cartoes do topo: o rotulo diz que vale so para os blocos de contas.
ROTULO_FILTRO = "Origem (só blocos de contas)"
AVISO_FILTRO = "o filtro Origem vale só para os blocos de contas de anfitrião, não para os cartões do topo"

# Criterio do guia sobre espacos_reais `e` (vira o CTE no_guia da BASE do sync). Parametro: %(ocultos)s.
GUIA = f"""not coalesce(e.pausado, false) and not coalesce(e.revisao_oculto, false)
           and (e.fora_busca_ate is null or e.fora_busca_ate < (now() at time zone '{TZ}')::date)
           and coalesce(e.aprovacao, 'aprovado') = 'aprovado'
           and e.protocol <> all(%(ocultos)s)
           and exists (select 1 from dados.fotos_espacos f where f.venue_id = e.id)
           and not exists (select 1 from dados.revisoes_anuncios s where s.venue_id = e.id
                           and s.resultado = 'suspenso_equipe'
                           and not exists (select 1 from dados.revisoes_anuncios l where l.venue_id = e.id
                                           and l.resultado = 'liberado_equipe' and l.em > s.em))
           and not exists (select 1 from dados.perfis b where b.id = e.owner_id
                           and b.bloqueio_status in ('pendente', 'bloqueado'))"""

# Aceite gravado antes de a conta existir fica sem user_id: casa pelo e-mail, dentro da consulta.
_ACEITE = """exists (select 1 from dados.aceites_termos a where a.perfil = '{perfil}'
                     and (a.user_id = p.id or (a.user_id is null and lower(a.email) = lower(p.email))))"""

# Usa as CTEs de sync_primeira_fila.BASE (perfis_reais, espacos_reais e no_guia, ja sem os perfis de teste).
CONSULTA = f"""
    select (p.created_at at time zone '{TZ}')::date, o.utm_source, o.utm_medium, o.utm_campaign,
           coalesce(o.clique_anuncio, false),
           coalesce(o.email_confirmado, true), left(p.id::text, 8),
           (select count(*) from espacos_reais e where e.owner_id = p.id),
           (select count(*) from espacos_reais e where e.owner_id = p.id
              and exists (select 1 from dados.fotos_espacos f where f.venue_id = e.id)),
           (select count(*) from espacos_reais e where e.owner_id = p.id and e.preco is not null),
           (select count(*) from espacos_reais e where e.owner_id = p.id
              and exists (select 1 from dados.agenda_espacos a where a.venue_id = e.id
                          and a.date >= (now() at time zone '{TZ}')::date)),
           p.documento is not null,
           exists (select 1 from dados.contas_recebimento r where r.owner_id = p.id),
           (select count(*) from no_guia g where g.owner_id = p.id),
           (select count(*) from conversas_reais c join espacos_reais e on e.id = c.venue_id where e.owner_id = p.id)
             + (select count(*) from reservas_reais r join espacos_reais e on e.id = r.venue_id where e.owner_id = p.id),
           (select string_agg(e.protocol, ' ' order by e.created_at) from espacos_reais e where e.owner_id = p.id),
           {_ACEITE.format(perfil='anfitriao')},
           {_ACEITE.format(perfil='hospede')},
           exists (select 1 from reservas_reais r where r.guest_id = p.id),
           exists (select 1 from dados.hunter_conversas h
                    where h.metadados->>'marco' = 'cadastrado' and lower(h.metadados->>'email') = lower(p.email)
                      and exists (select 1 from dados.hunter_envios v where v.lead_id = h.lead_id
                                    and v.enviado_em < p.created_at
                                  union all
                                  select 1 from dados.hunter_leads l where l.id = h.lead_id
                                    and l.disparado_em < p.created_at))
      from perfis_reais p left join dados.origem_contas o on o.conta_id = p.id"""

PASSOS = [("email", "E-mail confirmado"), ("espaco", "Espaco cadastrado"), ("fotos", "Fotos"), ("preco", "Preco"),
          ("agenda", "Datas abertas na agenda"), ("documento", "CPF ou CNPJ"), ("recebimento", "Pix ou conta"),
          ("guia", "Anuncio no guia")]
ROTULO_COM_ESPACO = "Anfitriao com espaco"
ROTULO_INICIOU = "Iniciou como anfitriao sem espaco"
ROTULO_SO_RESERVA = "So reserva"
ROTULO_HUNTER = "Tocados pelo Hunter antes do cadastro"
ROTULO_CLIQUE = "Contas com clique no anuncio"
TIPOS = [("espaco", ROTULO_COM_ESPACO), ("iniciou", ROTULO_INICIOU), ("so_reserva", ROTULO_SO_RESERVA)]
BASE = fl.Base("base_pf_origem", [("origem_conta", "Origem", fl.TODAS)],
               [("conta", "Contas criadas")] + PASSOS + [("completos", "Os 8 passos"), ("pedidos", "Com pedido de cliente"),
                                                         ("iniciou", ROTULO_INICIOU), ("so_reserva", ROTULO_SO_RESERVA),
                                                         ("hunter", ROTULO_HUNTER), ("clique", ROTULO_CLIQUE)])
FUNIL = [("Contas criadas", "conta")] + [(r, k) for k, r in PASSOS] + [("Fizeram os 8 passos", "completos"),
                                                                       ("Receberam pedido de cliente", "pedidos")]
CAB_LISTA = ["Conta", "Entrou", "Origem", "Espacos", "Onde parou"]


def origem(utm_source, clique, utm_medium=None, utm_campaign=None):
    """Ultimo toque: o utm gravado no cadastro. Clique no anuncio (fbclid) so vence quando o utm e da Meta ou falta."""
    s, m = (utm_source or "").strip().lower(), (utm_medium or "").strip().lower()
    c = (utm_campaign or "").strip().lower()
    if not s:
        return CLIQUE_META if clique else SEM_UTM
    if s in META:
        return CLIQUE_META if clique else LINK_COMERCIAL
    if s == "comercial":
        return LINK_COMERCIAL
    if m == "disparo" and s == "whatsapp":
        return HUNTER_WHATSAPP
    if m == "disparo" and s in ("email", "e-mail"):
        return PROSPECCAO_PRODUTOR if c == CAMPANHA_PRODUTOR else HUNTER_EMAIL
    if s in ("ig", "instagram"):
        return "Instagram"
    if s == "whatsapp":
        return "WhatsApp"
    nome = s.capitalize()[:30]
    return nome if fl.seguro(nome) else "Outra utm"


def passos(email, espacos, fotos, preco, agenda, documento, recebimento, guia, pedidos):
    p = {"conta": 1, "email": int(bool(email)), "espaco": int(espacos > 0), "fotos": int(fotos > 0),
         "preco": int(preco > 0), "agenda": int(agenda > 0), "documento": int(bool(documento)),
         "recebimento": int(bool(recebimento)), "guia": int(guia > 0), "pedidos": int(pedidos > 0)}
    p["completos"] = int(all(p[k] for k, _ in PASSOS))
    return p


def tipo_conta(espacos, aceite_anfitriao, aceite_hospede, reservou):
    """Anfitriao = conta com espaco. Sem espaco: so reserva quem reservou ou aceitou so os termos de hospede; o resto
    iniciou como anfitriao (o criar conta abre como anfitriao, e conta pelo Google pode nao ter aceite gravado)."""
    if espacos > 0:
        return "espaco"
    if reservou or (aceite_hospede and not aceite_anfitriao):
        return "so_reserva"
    return "iniciou"


def onde_parou(p):
    falta = [r for k, r in PASSOS if not p[k]]
    if not falta:
        return "Recebeu pedido de cliente" if p["pedidos"] else "Fez os 8 passos; sem pedido de cliente ainda"
    if not p["email"]:
        return "Nao confirmou o e-mail"
    if not p["espaco"]:
        return "Entrou e nao cadastrou espaco"
    return "Falta: " + ", ".join(falta)


def _etapas(email, n, anfitriao, hospede, reservou, hunter, origem_conta):
    """Clique no anuncio = origem da conta e o anuncio da Meta: o link da bio do Instagram tambem leva fbclid."""
    p = passos(email, *n)
    tipo = tipo_conta(n[0], anfitriao, hospede, reservou)
    return dict(p, iniciou=int(tipo == "iniciou"), so_reserva=int(tipo == "so_reserva"), hunter=int(bool(hunter)),
                clique=int(origem_conta == CLIQUE_META))


def _registros(consulta):
    """consulta: (dia, utm_source, utm_medium, utm_campaign, clique, email, conta, 8 contagens, protocolos, aceite
    anfitriao, aceite hospede, reservou, hunter antes)."""
    for dia, src, medium, campanha, clique, email, conta, *n, protocolos, anfitriao, hospede, reservou, hunter in consulta:
        o = origem(src, clique, medium, campanha)
        yield dia, conta, o, _etapas(email, n, anfitriao, hospede, reservou, hunter, o), protocolos


def linhas(consulta):
    return BASE.agregar((dia, {"origem_conta": o}, p) for dia, _, o, p, _ in _registros(consulta))


def lista(consulta):
    """Uma linha por conta com utm (mais nova primeiro): onde parou hoje."""
    regs = sorted((r for r in _registros(consulta) if r[2] != SEM_UTM), key=lambda r: (r[0], r[1]), reverse=True)
    return [[conta, dia.strftime("%d/%m/%y"), o, protocolos or "Nenhum", onde_parou(p)]
            for dia, conta, o, p, protocolos in regs]


def coletar(cur, base_sql, params):
    cur.execute(base_sql + CONSULTA, params)
    return cur.fetchall()


def cartao_clique(ctl):
    """Contas do banco com origem "Anuncio da Meta (clique)" (fbclid com utm da Meta ou sem utm), sem o filtro de
    origem: vai ao lado dos cadastros que a Meta atribui, que sao outro numero (atribuicao do Gerenciador)."""
    flt = fl.Filtros(ctl, BASE)
    return fl.CartaoVivo(ROTULO_CLIQUE, flt.soma_p("clique", "A", origem_conta=False),
                         flt.soma_p("clique", "B", origem_conta=False))


def campo(linhas_base):
    return fl.campo_lista("origem_conta", ROTULO_FILTRO, BASE.opcoes(linhas_base, "origem_conta") or [SEM_UTM], span=2)


def blocos(painel, ctl, linhas_base, consulta):
    if not linhas_base:
        return
    flt = fl.Filtros(ctl, BASE)
    origens = BASE.opcoes(linhas_base, "origem_conta")
    painel.linha(*(fl.CartaoVivo(rotulo, flt.soma_p(etapa, "A"), flt.soma_p(etapa, "B"))
                   for etapa, rotulo in [("conta", "Contas criadas")] + TIPOS + [("hunter", ROTULO_HUNTER)]))
    painel.linha(
        fl.FunilVivo("Anfitriao por origem: da conta ao pedido de cliente (contas criadas no periodo A)", flt, FUNIL,
                     altura=420, subtitulo="Estado de hoje · use o campo Origem da conta no topo · mesmos 8 passos da"
                                           " aba Anfitrioes da equipe da PF · origem gravada desde 19/11"))
    painel.linha(
        fl.por_dimensao("Contas por origem no periodo A", flt, "origem_conta", origens,
                        [("Contas", "soma", "conta"), ("Com espaco", "soma", "espaco"),
                         ("No guia", "soma", "guia"), ("8 passos", "soma", "completos"),
                         ("% 8 passos", "taxa", "completos"), ("Com pedido", "soma", "pedidos"),
                         ("Iniciou sem espaco", "soma", "iniciou"), ("So reserva", "soma", "so_reserva"),
                         ("Hunter antes", "soma", "hunter")],
                        cabecalho_dim="Origem"))
    tabela = lista(consulta)
    if tabela:
        painel.linha(dp.Tabela("Onde parou cada conta que chegou com utm (desde 19/11, mais nova primeiro)", CAB_LISTA,
                               tabela, spans=[2, 1, 3, 2, 4]))
