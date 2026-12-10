from html import escape

import pandas as pd
import streamlit as st
from google.api_core.exceptions import GoogleAPIError
from requests import RequestException

from estatisticas import consultar_ranking_global
from football_data import ErroFootballData, consultar_football_data
from jogos import obter_jogos_por_dia
from noticias import obter_noticias_por_tema


def _mover_carrossel(chave: str, direcao: int, quantidade: int) -> None:
    indice_atual = st.session_state.get(chave, 0)
    # o carrossel volta ao início depois da última notícia
    st.session_state[chave] = (indice_atual + direcao) % quantidade


def _ir_para_tela(tela: str) -> None:
    st.session_state.tela = tela


def _html_card_noticia(noticia: dict, indice: int, quantidade: int) -> str:
    """Monta um cartão compacto para a notícia caber no painel de 600 px."""
    titulo = escape(str(noticia.get("titulo", "Notícia sem título")))
    resumo = escape(str(noticia.get("resumo", "")))
    imagem = str(noticia.get("imagem") or "").strip()
    categoria = escape(str(noticia.get("categoria", "Apostas e sociedade")))

    data = noticia.get("publicada_em")
    data_formatada = (
        data.strftime("%d/%m/%Y às %H:%M") if data else "Data não identificada"
    )
    data_formatada = escape(data_formatada)

    imagem_html = ""
    if imagem.startswith("https://"):
        imagem_html = (
            f'<img class="dash-noticia-imagem" src="{escape(imagem, quote=True)}" '
            'alt="Imagem da notícia" loading="lazy">'
        )

    return f"""
    <style>
    .st-key-container2 h1.titulo {{
        color: #111111 !important;
        margin-top: 0.1rem !important;
        margin-bottom: 0.35rem !important;
      }}
    .st-key-container2 .st-key-inside-container {{
        background: #ffffff !important;
        padding: 9px !important;
        border-radius: 12px !important;
      }}
    .dash-noticia-card {{
        color: #111111 !important;
        background: #ffffff;
        margin: 0;
        padding: 0;
        overflow: hidden;
      }}
    .dash-noticia-card * {{ box-sizing: border-box; }}
    .dash-noticia-titulo {{
        color: #111111 !important;
        font-size: 17px;
        font-weight: 700;
        line-height: 1.28;
        margin: 0 0 7px 0;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
        overflow-wrap: anywhere;
      }}
    .dash-noticia-imagem {{
        width: 100%;
        height: 250px;
        display: block;
        object-fit: cover;
        object-position: center;
        border-radius: 8px;
        margin: 0 0 7px 0;
      }}
    .dash-noticia-resumo {{
        color: #111111 !important;
        font-size: 12px;
        line-height: 1.42;
        margin: 0 0 6px 0;
        display: -webkit-box;
        -webkit-line-clamp: 3;
        -webkit-box-orient: vertical;
        overflow: hidden;
        overflow-wrap: anywhere;
      }}
    .dash-noticia-meta {{
        color: #333333 !important;
        font-size: 10px;
        line-height: 1.3;
        margin: 0;
      }}
    </style>
    <div class="dash-noticia-card">
      <div class="dash-noticia-titulo">{titulo}</div>
      {imagem_html}
      <div class="dash-noticia-resumo">{resumo}</div>
      <div class="dash-noticia-meta">{data_formatada} · {categoria} · Notícia {indice + 1} de {quantidade} · Agência Brasil</div>
    </div>
    """


def _html_jogo(jogo: dict) -> str:
    """Uma linha: Mandante x Visitante horário (tudo em uma linha só)."""
    mandante = escape(jogo["mandante"])
    visitante = escape(jogo["visitante"])
    horario = escape(jogo["horario"])
    return (
        f'<h3 class="texto">{mandante} x {visitante}'
        f" <small>{horario}</small></h3>"
    )


def _mostrar_carrossel_do_tema(noticias: list[dict], numero_aba: int) -> None:
    """Mostra o carrossel (cartão + botões) de UM tema, com posição própria."""
    if not noticias:
        st.info("Nenhuma notícia recente encontrada para este tema.")
        return

    # mantém a cor das abas em todos os estados
    st.markdown(
        """
        <style>
            /* texto das abas sempre verde */
            .st-key-container2 [data-testid="stTab"],
            .st-key-container2 [data-testid="stTab"] *,
            .st-key-container2 [role="tab"],
            .st-key-container2 [role="tab"] *{
            color: #1B8A3A !important;
            }
            .st-key-container2 [data-testid="stTab"] p{
            font-size: 13px;
            }
            /* linha da aba selecionada: qualquer elemento da lista
                de abas que NÃO seja uma aba */
            .st-key-container2 [role="tablist"] > :not([role="tab"]) {
            background-color: #1B8A3A !important;
            }
            .st-key-container2 [data-testid="stTab"][aria-selected="true"]::after {
            background-color: #1B8A3A !important;
            }

            .stVerticalBlock[class*="st-key-carrossel_noticias_"] {
                display: grid;
                grid-template-columns: 2.75rem minmax(0, 1fr) 2.75rem;
                gap: 0.5rem;
                align-items: center;
            }

            .stVerticalBlock[class*="st-key-carrossel_noticias_"] .stButton button {
                width: 100%;
                min-height: 4.5rem;
                padding: 0.25rem;
                background-color: var(--menu-botao);
                color: var(--menu-icone);
            }

            .stVerticalBlock[class*="st-key-carrossel_noticias_"] .stButton button:enabled:hover {
                background-color: var(--menu-botao-hover);
            }

            .stVerticalBlock[class*="st-key-carrossel_noticias_"] .stButton button:disabled {
                opacity: 0.45;
            }

            .stVerticalBlock[class*="st-key-carrossel_noticias_"] .stButton button p {
                position: absolute;
                width: 1px;
                height: 1px;
                overflow: hidden;
                clip-path: inset(50%);
                white-space: nowrap;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )
    
    chave = f"noticia_atual_{numero_aba}"  # cada aba guarda sua própria posição
    quantidade = len(noticias)
    indice = st.session_state.get(chave, 0) % quantidade
    st.session_state[chave] = indice
    noticia = noticias[indice]

    with st.container(key=f"carrossel_noticias_{numero_aba}"):
        st.button(
            "Notícia anterior",
            icon=":material/chevron_left:",
            key=f"noticia_anterior_{numero_aba}",
            on_click=_mover_carrossel,
            args=(chave, -1, quantidade),
            disabled=quantidade < 2,
            width="stretch",
            wrap=True,
        )
        st.markdown(
            _html_card_noticia(noticia, indice, quantidade),
            unsafe_allow_html=True,
        )
        st.button(
            "Próxima notícia",
            icon=":material/chevron_right:",
            key=f"noticia_proxima_{numero_aba}",
            on_click=_mover_carrossel,
            args=(chave, 1, quantidade),
            disabled=quantidade < 2,
            width="stretch",
            wrap=True,
        )
    st.link_button("Ler notícia na Agência Brasil", noticia["url"], width="stretch")


def _mostrar_classificacao():
    try:
        with st.spinner("Carregando classificação..."):
            dados_tabela = consultar_football_data("/competitions/BSA/standings")
    except ErroFootballData as erro:
        st.error(str(erro))
        return

    if dados_tabela.get("standings"):
        st.markdown(
            '<h4 class="titulo">Classificação Brasileirão</h4>',
            text_alignment="center",
            unsafe_allow_html=True,
        )

        tabela_brasileirao = dados_tabela["standings"][0]["table"]

        linhas_formatadas = []
        for item in tabela_brasileirao:
            jogos = item["playedGames"]
            pontos = item["points"]
            aproveitamento = (
                round((pontos / (jogos * 3)) * 100, 1)
                if jogos > 0
                else 0.0
            )

            linhas_formatadas.append({
                "Pos": item["position"],
                "Escudo": item["team"]["crest"],
                "Time": (
                    item["team"].get("shortName")
                    or item["team"]["name"]
                ),
                "P": pontos,
                "J": jogos,
                "V": item["won"],
                "E": item["draw"],
                "D": item["lost"],
                "SG": item["goalDifference"],
                "Aproveitamento (%)": aproveitamento,
            })

        df = pd.DataFrame(linhas_formatadas)

        st.dataframe(
            df,
            column_config={
                "Escudo": st.column_config.ImageColumn(
                    "Escudo", width="small"
                ),
            },
            hide_index=True,
            width="stretch",
        )
    else:
        st.info("Tabela de classificação não disponível no momento.")


def mostrar_ranking(db):
    st.markdown(
        '<h4 class="titulo">Ranking Global</h4>',
        text_alignment="center",
        unsafe_allow_html=True,
    )
    try:
        with st.spinner("Carregando ranking..."):
            ranking = consultar_ranking_global(db)
    except GoogleAPIError:
        st.warning("Não foi possível carregar o ranking. Tente novamente.")
        return

    if ranking:
        st.dataframe(ranking, hide_index=True, width="stretch")
    else:
        st.info("O ranking aparecerá quando houver participantes nas salas.")


def mostrar_menu(db):
    with st.container(horizontal=True, horizontal_alignment="distribute"):
        st.button(
            "Perfil", icon=":material/person:", help="Abrir perfil",
            key="perfil_button", on_click=_ir_para_tela, args=("perfil",),
        )
        st.button(
            "Sobre", icon=":material/info:", help="Sobre o DashChamp",
            key="sobre_button", on_click=_ir_para_tela, args=("sobre",),
        )

    col1, col2, col3 = st.columns([1, 2, 1], gap="xlarge")

    with col1:
        with st.container(key="container1", height=600):
            
            # mantém as abas verdes em todos os estados
            st.markdown(
                """
                <style>
                    /* texto das abas sempre verde */
                    .st-key-container1 [data-testid="stTab"],
                    .st-key-container1 [data-testid="stTab"] *,
                    .st-key-container1 [role="tab"],
                    .st-key-container1 [role="tab"] * {
                    color: #1B8A3A !important;
                    }
                    .st-key-container1 [data-testid="stTab"] p {
                    font-size: 13px;
                    }
                    /* linha da aba selecionada: qualquer elemento da lista
                        de abas que NÃO seja uma aba */
                    .st-key-container1 [role="tablist"] > :not([role="tab"]) {
                    background-color: #1B8A3A !important;
                    }
                    .st-key-container1 [data-testid="stTab"][aria-selected="true"]::after {
                    background-color: #1B8A3A !important;
                    }
                </style>
                """,
                unsafe_allow_html=True,
            )
            
            classificacao, ranking = st.tabs(
                ["Classificação", "Ranking"], key="aba_classificacao_ranking", on_change="rerun",
            )
            if classificacao.open:
                with classificacao:
                    _mostrar_classificacao()
            if ranking.open:
                with ranking:
                    mostrar_ranking(db)

    with col2:
        with st.container(key="container2", height=600):
            st.markdown(
                '<h1 class="titulo">Notícias</h1>',
                text_alignment="center",
                unsafe_allow_html=True,
            )

            with st.container(key="inside-container"):
                try:
                    with st.spinner("Carregando notícias..."):
                        temas = obter_noticias_por_tema()
                except RequestException as erro:
                    st.warning(
                        "Não foi possível carregar as notícias da Agência"
                        f" Brasil. Detalhes: {erro}"
                    )
                else:
                    abas = st.tabs(list(temas))
                    for numero, (aba, noticias) in enumerate(
                        zip(abas, temas.values())
                    ):
                        with aba:
                            _mostrar_carrossel_do_tema(noticias, numero)

    with col3:
        with st.container(key="container3", height=600):
            st.markdown(
                '<h1 class="titulo">Jogos</h1>',
                text_alignment="center",
                unsafe_allow_html=True,
            )

            try:
                with st.spinner("Carregando jogos..."):
                    dias = obter_jogos_por_dia()
            except ErroFootballData as erro:
                st.warning(f"Não foi possível carregar os jogos. {erro}")
            else:
                if not dias:
                    st.info("Nenhum jogo com horário confirmado nos próximos 7 dias.")
                for rotulo, jogos in dias:
                    st.markdown(
                        f'<h3 class="texto-menor-jogos"><strong style="font-weight:800">{escape(rotulo)}</strong></h3>',
                        text_alignment="left",
                        unsafe_allow_html=True,
                    )
                    for jogo in jogos:
                        st.markdown(
                            _html_jogo(jogo),
                            text_alignment="left",
                            unsafe_allow_html=True,
                        )

    with st.container(horizontal=True, horizontal_alignment="center"):
        st.button("Salas", key="sala_button", on_click=_ir_para_tela, args=("salas",))
