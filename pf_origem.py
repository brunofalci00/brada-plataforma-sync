"""Anfitrioes da Primeira Fila por origem: em que passo param os que vieram da campanha (pedido do Bruno, 07/12).

Os 8 passos sao os da aba Anfitrioes da area da equipe da PF (lib/servidor/comercial.ts): conta, espaco, fotos, preco,
datas na agenda, CPF ou CNPJ, Pix ou conta, anuncio no guia. Mais o e-mail confirmado (quem nao confirma nunca entra)
e o pedido de cliente (conversa ou reserva num espaco da conta), que e o que vem depois.

Origem: dados.origem_contas (view de 07/12 sobre auth.users, so utm e se veio de clique em anuncio). A PF grava a
origem desde 19/11; conta mais antiga sai como "Sem utm". Cada conta entra na data em que foi criada, com o estado de
hoje, entao o periodo A/B do topo escolhe as contas pela data de entrada.

Anuncio no guia = mesmo criterio do site: com foto, nao pausado, nao oculto pela checagem, fora do periodo sem busca,
aprovado (aprovacao nula = anuncio de antes da regra de 01/12) e fora da lista de ocultos do site.
Nada de dado pessoal: a conta sai pelos 8 primeiros caracteres do id e os espacos pelo protocolo.
"""

import painel_filtros as fl
import dashboard_painel as dp

TZ = "America/Sao_Paulo"
OCULTOS_NO_SITE = ["PF-2026-6227", "PF-2026-8680"]  # content/site.ts ocultarEspacos (PF, 07/12)
META = {"meta", "facebook", "fb"}
SEM_UTM = "Sem utm"
CLIQUE_META = "Anuncio da Meta (clique)"
LINK_META = "Link do comercial (cupom LEAD sem clique)"  # utm meta sem fbclid: link do funil comercial (Gui, 07/12)
# Pedro (08/12) achou que o filtro mexia nos cartoes do topo: o rotulo diz que vale so para os blocos de contas.
ROTULO_FILTRO = "Origem (só blocos de contas)"
AVISO_FILTRO = "o filtro Origem vale só para os blocos de contas de anfitrião, não para os cartões do topo"

# Usa as CTEs de sync_primeira_fila.BASE (perfis_reais e espacos_reais ja sem os perfis de teste).
CONSULTA = f"""
    , no_guia as (
        select e.id, e.owner_id from espacos_reais e
         where not coalesce(e.pausado, false) and not coalesce(e.revisao_oculto, false)
           and (e.fora_busca_ate is null or e.fora_busca_ate < (now() at time zone '{TZ}')::date)
           and coalesce(e.aprovacao, 'aprovado') = 'aprovado'
           and e.protocol <> all(%(ocultos)s)
           and exists (select 1 from dados.fotos_espacos f where f.venue_id = e.id))
    select (p.created_at at time zone '{TZ}')::date, o.utm_source, coalesce(o.clique_anuncio, false),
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
           (select string_agg(e.protocol, ' ' order by e.created_at) from espacos_reais e where e.owner_id = p.id)
      from perfis_reais p left join dados.origem_contas o on o.conta_id = p.id"""

PASSOS = [("email", "E-mail confirmado"), ("espaco", "Espaco cadastrado"), ("fotos", "Fotos"), ("preco", "Preco"),
          ("agenda", "Datas abertas na agenda"), ("documento", "CPF ou CNPJ"), ("recebimento", "Pix ou conta"),
          ("guia", "Anuncio no guia")]
BASE = fl.Base("base_pf_origem", [("origem_conta", "Origem", fl.TODAS)],
               [("conta", "Contas criadas")] + PASSOS + [("completos", "Os 8 passos"), ("pedidos", "Com pedido de cliente")])
FUNIL = [("Contas criadas", "conta")] + [(r, k) for k, r in PASSOS] + [("Fizeram os 8 passos", "completos"),
                                                                       ("Receberam pedido de cliente", "pedidos")]
CAB_LISTA = ["Conta", "Entrou", "Origem", "Espacos", "Onde parou"]


def origem(utm_source, clique):
    s = (utm_source or "").strip().lower()
    if not s:
        return CLIQUE_META if clique else SEM_UTM
    if s in META:
        return CLIQUE_META if clique else LINK_META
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


def onde_parou(p):
    falta = [r for k, r in PASSOS if not p[k]]
    if not falta:
        return "Recebeu pedido de cliente" if p["pedidos"] else "Fez os 8 passos; sem pedido de cliente ainda"
    if not p["email"]:
        return "Nao confirmou o e-mail"
    if not p["espaco"]:
        return "Entrou e nao cadastrou espaco"
    return "Falta: " + ", ".join(falta)


def _registros(consulta):
    for dia, src, clique, email, conta, *n, protocolos in consulta:
        yield dia, conta, origem(src, clique), passos(email, *n), protocolos


def linhas(consulta):
    return BASE.agregar((dia, {"origem_conta": o}, p) for dia, _, o, p, _ in _registros(consulta))


def lista(consulta):
    """Uma linha por conta com utm (mais nova primeiro): onde parou hoje."""
    regs = sorted((r for r in _registros(consulta) if r[2] != SEM_UTM), key=lambda r: (r[0], r[1]), reverse=True)
    return [[conta, dia.strftime("%d/%m/%y"), o, protocolos or "Nenhum", onde_parou(p)]
            for dia, conta, o, p, protocolos in regs]


def coletar(cur, base_sql, params):
    cur.execute(base_sql + CONSULTA, dict(params, ocultos=OCULTOS_NO_SITE))
    return cur.fetchall()


def campo(linhas_base):
    return fl.campo_lista("origem_conta", ROTULO_FILTRO, BASE.opcoes(linhas_base, "origem_conta") or [SEM_UTM], span=2)


def blocos(painel, ctl, linhas_base, consulta):
    if not linhas_base:
        return
    flt = fl.Filtros(ctl, BASE)
    origens = BASE.opcoes(linhas_base, "origem_conta")
    painel.linha(
        fl.FunilVivo("Anfitriao por origem: da conta ao pedido de cliente (contas criadas no periodo A)", flt, FUNIL,
                     altura=420, subtitulo="Estado de hoje · use o campo Origem da conta no topo · mesmos 8 passos da"
                                           " aba Anfitrioes da equipe da PF · origem gravada desde 19/11"))
    painel.linha(
        fl.por_dimensao("Contas por origem no periodo A", flt, "origem_conta", origens,
                        [("Contas", "soma", "conta"), ("Com espaco", "soma", "espaco"),
                         ("No guia", "soma", "guia"), ("8 passos", "soma", "completos"),
                         ("% 8 passos", "taxa", "completos"), ("Com pedido", "soma", "pedidos")],
                        cabecalho_dim="Origem"))
    tabela = lista(consulta)
    if tabela:
        painel.linha(dp.Tabela("Onde parou cada conta que chegou com utm (desde 19/11, mais nova primeiro)", CAB_LISTA,
                               tabela, spans=[2, 1, 3, 2, 4]))
