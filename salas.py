import secrets
import string
from datetime import datetime, timezone

import streamlit as st
from firebase_admin import auth
from google.api_core.exceptions import GoogleAPICallError
from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter

from detalhes_sala import formatar_data_brasilia, obter_numero_rodada
from palpites_db import em_prazo, obter_rodada, rotulo_rodada
from salas_db import encerrar_rodadas, obter_participacoes

def _ir_para_tela(tela: str) -> None:
    st.session_state.tela = tela

def _ir_para_sala(tela: str, sala_id: str) -> None:
    st.session_state.tela = tela
    st.session_state.sala_id = sala_id
    
def _gerar_codigo():
    letras = string.ascii_uppercase
    return ''.join(secrets.choice(letras) for _ in range(4))


def _sala_disponivel(dados, agora, codigo=None):
    fecha_em = dados.get("fechaEm")
    visibilidade = str(dados.get("visibilidade", "")).strip().casefold()
    acesso_permitido = (
        visibilidade in {"pública", "publica"} if codigo is None else dados.get("codigo") == codigo
    )
    return not dados.get("encerradaEm") and acesso_permitido and em_prazo(fecha_em, agora)


def _listar_salas(db, uid):
    # separa as participações em andamento o histórico e as salas abertas para entrada
    minhas_salas = {}
    salas_antigas = {}
    salas_disponiveis = []
    salas = list(db.collection("salas").stream())
    try:
        encerradas = encerrar_rodadas(db, salas=salas)
    except (GoogleAPICallError, ValueError):
        st.warning("Não foi possível atualizar as salas encerradas. Tente novamente.")
        encerradas = set()
    participacoes = obter_participacoes(db, salas, uid)
    agora = datetime.now(timezone.utc)
    for sala in salas:
        dados = sala.to_dict()
        if sala.id in participacoes:
            if dados.get("encerradaEm") or sala.id in encerradas:
                salas_antigas[sala.id] = dados["nome"]
            else:
                minhas_salas[sala.id] = dados["nome"]
        elif _sala_disponivel(dados, agora):
            total = dados.get("totalParticipantes")
            if type(total) is not int or total < 0:
                participantes = sala.reference.collection("participantes")
                total = sum(1 for _ in participantes.stream())
            if total:
                salas_disponiveis.append((sala, dados, total))

    return minhas_salas, salas_antigas, salas_disponiveis


def _registrar_participante(transacao, db, sala_ref, uid, nome_usuario, codigo=None):
    dados = sala_ref.get(transaction=transacao).to_dict() or {}
    if not _sala_disponivel(dados, datetime.now(timezone.utc), codigo):
        return "Esta sala não está disponível para entrada."
    rodada = obter_rodada(db, dados.get("rodadaId"), transacao)
    if rodada is not None and rodada.to_dict().get("encerradaEm"):
        return "Esta sala não está disponível para entrada."

    participantes = sala_ref.collection("participantes")
    # confere as vagas na mesma transação que registra a entrada
    jogadores = list(participantes.stream(transaction=transacao))
    if any(jogador.id == uid for jogador in jogadores):
        return None
    if len(jogadores) >= dados.get("maxJogadores", 0):
        return "Esta sala está lotada."

    transacao.create(participantes.document(uid), {
        "nome": nome_usuario,
        "uid": uid,
        "entrouEm": firestore.SERVER_TIMESTAMP,
        "pontos": 0,
    })
    transacao.update(sala_ref, {"totalParticipantes": len(jogadores) + 1})
    return None


def _entrar_na_sala(db, sala_ref, uid, nome_usuario, codigo=None):
    try:
        entrar = firestore.transactional(_registrar_participante)
        erro = entrar(db.transaction(), db, sala_ref, uid, nome_usuario, codigo)
    except (GoogleAPICallError, ValueError):
        erro = "Não foi possível entrar na sala. Tente novamente."

    if erro:
        st.warning(erro)
    else:
        _ir_para_sala("detalhes_sala", sala_ref.id)
        st.rerun()


@firestore.transactional
def _criar_sala(transacao, sala_ref, rodada_ref, uid, nome_usuario, dados):
    rodada = rodada_ref.get(transaction=transacao).to_dict() or {}
    if rodada.get("aberta") != "sim" or rodada.get("encerradaEm"):
        return "Esta rodada está fechada para novas salas."

    # o primeiro jogo define o horário de fechamento da sala
    jogos = rodada_ref.collection("jogos").order_by("inicioEm").limit(1)
    primeiro = next(jogos.stream(transaction=transacao), None)
    jogo = primeiro.to_dict() if primeiro is not None else {}
    if jogo.get("resultado") is not None or not em_prazo(jogo.get("inicioEm"), datetime.now(timezone.utc)):
        return "O prazo para criar salas nesta rodada terminou."

    transacao.create(sala_ref, {
        **dados,
        "rodadaId": rodada_ref.id,
        "donoUid": uid,
        "totalParticipantes": 1,
        "fechaEm": jogo["inicioEm"],
        "criadoEm": firestore.SERVER_TIMESTAMP,
    })
    transacao.create(sala_ref.collection("participantes").document(uid), {
        "nome": nome_usuario,
        "uid": uid,
        "entrouEm": firestore.SERVER_TIMESTAMP,
        "pontos": 0,
    })
    return None


def salas(db, uid):
    
    user = auth.get_user(uid)
    nome_usuario = user.display_name
    
    st.title("Salas")
    salas_player, salas_antigas, salas_disponiveis = _listar_salas(db, uid)
    col1, col2, col3 = st.columns([1, 2, 1], gap="xlarge")

    with col1, st.container(key="salas_criar", height=600):
        st.markdown('<h2 class="titulo">Criar sala</h2>', text_alignment="center", unsafe_allow_html=True)
        
        nome_sala = st.text_input("Nome da sala", key="nome_sala")
        
        max_jogadores = st.number_input(
            "Número máximo de jogadores", 
            min_value=1, 
            max_value=8, 
            value=8, 
            step=1,
            key="max_jogadores"
        )
        
        consulta_rodadas = db.collection("rodadas").where(filter=FieldFilter("aberta", "==", "sim"))
        rodadas_abertas = {doc.id: doc.to_dict() for doc in consulta_rodadas.stream()}

        rodada_id = st.selectbox(
            "Rodada do campeonato",
            options=sorted(rodadas_abertas, key=lambda id_: rodadas_abertas[id_]["numero"]),
            format_func=lambda id_: rotulo_rodada(id_, rodadas_abertas[id_]),
            key="rodada_campeonato",
            placeholder="Não há rodadas abertas" if not rodadas_abertas else None,
        )

        inicio_primeiro_jogo = None
        if rodada_id is not None:
            rodada_ref = db.collection("rodadas").document(rodada_id)
            jogos = rodada_ref.collection("jogos")
            primeiro = next(jogos.order_by("inicioEm").limit(1).stream(), None)
            if primeiro is not None:
                inicio_primeiro_jogo = primeiro.to_dict().get("inicioEm")
            if inicio_primeiro_jogo is None:
                st.warning("Não foi possível identificar o horário do primeiro jogo desta rodada.")
            elif not em_prazo(inicio_primeiro_jogo, datetime.now(timezone.utc)):
                st.caption("O prazo para criar salas nesta rodada terminou.")

        visibilidade = st.radio(
            "Visibilidade da sala",
            options=["Pública", "Privada"],
            key="visibilidade"
        )

        criar_sala = st.button(
            "Criar sala", type="primary", width="stretch",
            disabled=not em_prazo(inicio_primeiro_jogo, datetime.now(timezone.utc)),
        )
        if criar_sala and rodada_id is not None:
            if nome_sala.strip():
                sala_ref = db.collection("salas").document()
                dados = {
                    "nome": nome_sala.strip(),
                    "codigo": _gerar_codigo(),
                    "visibilidade": visibilidade,
                    "maxJogadores": max_jogadores,
                }
                try:
                    erro = _criar_sala(db.transaction(), sala_ref, rodada_ref, uid, nome_usuario, dados)
                except (GoogleAPICallError, ValueError):
                    erro = "Não foi possível criar a sala. Tente novamente."
                if erro:
                    st.warning(erro)
                else:
                    salas_player[sala_ref.id] = nome_sala.strip()
                    st.success(f"Sala criada! ID: {sala_ref.id}")
            else:
                st.error("Por favor, complete todos os campos.")

    with col2, st.container(key="salas_minhas", height=600):
        st.markdown('<h2 class="titulo">Minhas salas</h2>', text_alignment="center", unsafe_allow_html=True)
        if not salas_player:
            st.caption("Você não participa de nenhuma sala em andamento.")

        for sala in salas_player:
            st.button(
                salas_player[sala], key=f"abrir_sala_{sala}",
                on_click=_ir_para_sala, args=("detalhes_sala", sala), width="stretch",
            )

        with st.expander("Salas antigas", key="salas_antigas_expander"):
            if not salas_antigas:
                st.caption("Você ainda não tem salas encerradas.")
            for sala_id, nome in salas_antigas.items():
                st.button(
                    nome, key=f"abrir_sala_{sala_id}",
                    on_click=_ir_para_sala, args=("detalhes_sala", sala_id), width="stretch",
                )

    with col3, st.container(key="salas_entrar", height=600):
        st.markdown('<h2 class="titulo">Entrar em uma sala</h2>', text_alignment="center", unsafe_allow_html=True)
        if not salas_disponiveis:
            st.caption("Nenhuma sala pública disponível.")

        # reutiliza o número da rodada nas salas vinculadas a ela
        numeros_rodadas = {}
        for sala, dados, total in salas_disponiveis:
            rodada_id_sala = dados.get("rodadaId")
            if rodada_id_sala not in numeros_rodadas:
                numeros_rodadas[rodada_id_sala] = obter_numero_rodada(db, rodada_id_sala)
            numero = numeros_rodadas[rodada_id_sala]
            limite = dados.get("maxJogadores", 0)
            lotada = total >= limite

            with st.container(border=True):
                st.subheader(dados["nome"])
                st.markdown(f"**Jogadores:** {total}/{limite}")
                st.markdown(f"**Rodada:** {numero if numero is not None else 'Não informada'}")
                st.markdown(f"**Fecha em:** {formatar_data_brasilia(dados['fechaEm'])}")
                if st.button(
                    "Sala lotada" if lotada else "Entrar",
                    key=f"entrar_publica_{sala.id}",
                    width="stretch",
                    disabled=lotada,
                ):
                    _entrar_na_sala(db, sala.reference, uid, nome_usuario)

        codigo_sala = st.text_input("Código da sala", key="codigo_sala")

        if st.button("Entrar com código", type="primary", width="stretch"):
            codigo = codigo_sala.strip().upper()
            if len(codigo) != 4:
                st.error("Digite um código de 4 caracteres.")
            else:
                consulta = db.collection("salas").where(filter=FieldFilter("codigo", "==", codigo))
                agora = datetime.now(timezone.utc)
                correspondencias = [
                    sala for sala in consulta.stream() if _sala_disponivel(sala.to_dict(), agora, codigo)
                ]
                if len(correspondencias) == 1:
                    _entrar_na_sala(db, correspondencias[0].reference, uid, nome_usuario, codigo)
                else:
                    st.error("Código de sala inválido.")

    with st.container(horizontal=True, horizontal_alignment="center"):
        st.button("Voltar", key="voltar_button", on_click=_ir_para_tela, args=("menu",))
