import datetime
import zoneinfo
from html import escape

import streamlit as st
from firebase_admin import auth, exceptions
from google.api_core.exceptions import GoogleAPICallError, GoogleAPIError

from palpites_db import em_prazo, obter_rodada, palpites_confirmados
from salas_db import encerrar_rodadas, ordenar_participantes, sair_da_sala
from usuarios import MEDALHAS, obter_fotos_perfil

MESES = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho",
    "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)


def obter_numero_rodada(db, rodada_id):
    rodada = obter_rodada(db, rodada_id)
    return rodada.to_dict().get("numero") if rodada is not None else None


def formatar_data_brasilia(data):
    data_brasilia = data.astimezone(zoneinfo.ZoneInfo("America/Sao_Paulo"))
    mes = MESES[data_brasilia.month - 1]
    return f"{data_brasilia.day} de {mes} às {data_brasilia:%H:%M}"


def _ir_para_tela(tela: str) -> None:
    st.session_state.tela = tela
    
def detalhes_sala(db, uid, sala_id):
    st.title("Detalhes da Sala")
    st.button("Voltar", key="voltar_button", on_click=_ir_para_tela, args=("salas",))
    sala_ref = db.collection("salas").document(sala_id)
    sala_doc = sala_ref.get()

    if not sala_doc.exists:
        st.error("Sala não encontrada.")
        return

    sala_data = sala_doc.to_dict()
    rodada = obter_rodada(db, sala_data.get("rodadaId"))
    dados_rodada = rodada.to_dict() if rodada is not None else {}
    prazo_terminou = bool(dados_rodada.get("encerradaEm")) or not em_prazo(
        sala_data.get("fechaEm"), datetime.datetime.now(datetime.timezone.utc),
    )
    # tenta encerrar a sala ao abrir seus detalhes após o fim do prazo
    if prazo_terminou and not sala_data.get("encerradaEm"):
        try:
            encerrar_rodadas(db, rodadas_apuradas=(rodada,) if rodada is not None else (), salas=(sala_doc,))
            sala_data = sala_ref.get().to_dict() or sala_data
        except (GoogleAPICallError, ValueError):
            st.warning("Não foi possível atualizar o encerramento desta sala.")

    participantes = {doc.id: doc.to_dict() for doc in sala_ref.collection("participantes").stream()}
    if uid not in participantes:
        st.warning("Você não participa desta sala.")
        return

    encerrada = bool(sala_data.get("encerradaEm"))
    if encerrada:
        st.info("Sala encerrada. Disponível apenas para consulta.")

    col1, col2, col3 = st.columns(3, gap="large")
    dono_uid = sala_data["donoUid"]
    # usa os nomes salvos na sala se o firebase auth estiver indisponível
    nomes = {jogador_uid: dados.get("nome") or "Sem nome" for jogador_uid, dados in participantes.items()}
    fotos = {jogador_uid: dados.get("fotoUrl") for jogador_uid, dados in participantes.items()}
    try:
        usuarios = auth.get_users([auth.UidIdentifier(jogador_uid) for jogador_uid in participantes])
    except exceptions.FirebaseError:
        st.warning("Não foi possível consultar os nomes atuais dos participantes.")
    else:
        nomes.update({usuario.uid: usuario.display_name for usuario in usuarios.users if usuario.display_name})
        fotos.update({usuario.uid: usuario.photo_url for usuario in usuarios.users if usuario.photo_url})

    # lê a foto atual da conta para usar a mesma imagem em todas as salas
    try:
        fotos.update(obter_fotos_perfil(db, participantes))
    except GoogleAPIError:
        st.warning("Não foi possível carregar as fotos de perfil atualizadas.")

    with col1, st.container(border=True, width=600, height="stretch"):
        numero_rodada = dados_rodada.get("numero")
        st.markdown('<h2 class="titulo-branco">Informações da Sala:</h2>', unsafe_allow_html=True)
        st.markdown(f"**Dono da Sala:** {escape(nomes.get(dono_uid, 'Não encontrado'))}")
        st.markdown(f"**Nome da Sala:** {escape(sala_data['nome'])}")
        st.markdown(f"**Número Máximo de Jogadores:** {sala_data['maxJogadores']}")
        st.markdown(f"**Rodada do Campeonato:** {numero_rodada if numero_rodada is not None else 'Não informada'}")
        if not encerrada:
            st.markdown(f"**Código da Sala:** {sala_data['codigo']}")
        st.markdown(f"**Jogos começam:** {formatar_data_brasilia(sala_data['fechaEm'])}")
        st.markdown(f"**Visibilidade:** {sala_data['visibilidade']}")
        if not encerrada and st.button(
            "Sair da sala", disabled=prazo_terminou,
            help="O prazo para sair termina no início do primeiro jogo.",
        ):
            try:
                erro = sair_da_sala(db.transaction(), db, sala_ref, uid)
            except (GoogleAPICallError, ValueError):
                erro = "Não foi possível sair desta sala. Tente novamente."
            if erro:
                st.warning(erro)
            else:
                st.session_state.pop("sala_id", None)
                _ir_para_tela("salas")
                st.rerun()

    with col2, st.container(border=True, width=600, height="stretch"):
        st.markdown('<h2 class="titulo-branco">Participantes:</h2>', unsafe_allow_html=True, text_alignment="center")
        with st.container(horizontal=True, horizontal_alignment="distribute"):
            st.markdown("Nickname", width="content")
            st.markdown("Pontos", width="content")
        for indice, (jogador_uid, jogador) in enumerate(ordenar_participantes(participantes)):
            with st.container(horizontal=True, vertical_alignment="center"):
                foto = fotos.get(jogador_uid)
                if foto:
                    st.image(foto, width=32)
                else:
                    st.markdown(":material/account_circle:", width="content")

                prefixo = "👑 " if jogador_uid == dono_uid else ""
                if indice < len(MEDALHAS):
                    prefixo = f"{MEDALHAS[indice][0]} {prefixo}"
                st.text(f"{prefixo}{nomes[jogador_uid]}")
                st.markdown(jogador.get("pontos", 0), text_alignment="right", width="stretch")

    with col3, st.container(border=True, width=600, height="stretch"):
        confirmou = palpites_confirmados(participantes[uid])
        st.markdown('<h2 class="titulo-branco">Palpites da sala</h2>', unsafe_allow_html=True, text_alignment="center")
        st.space(24)
        with st.container(horizontal=True, horizontal_alignment="center"):
            if encerrada and not confirmou:
                st.caption("Você não confirmou palpites nesta sala.")
            else:
                st.button(
                    "Ver palpites" if confirmou else "Palpitar",
                    width="content",
                    key="palpitar_button",
                    disabled=prazo_terminou and not confirmou,
                    help="O prazo para palpitar nesta sala terminou." if prazo_terminou and not confirmou else None,
                    on_click=_ir_para_tela,
                    args=("palpites",),
                )
