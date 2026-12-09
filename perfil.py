from html import escape

import streamlit as st
from firebase_admin import auth, exceptions
from google.api_core.exceptions import GoogleAPICallError

from sessoes import solicitar_logout
from usuarios import MEDALHAS, sincronizar_usuario, totais_medalhas


def _salvar_tema():
    st.session_state.tema = st.session_state.tema_widget


def limpar_edicao_perfil(uid=None):
    # limpa os dados temporários da edição ao trocar de tela ou conta
    if uid is not None:
        st.session_state.pop(f"codigo_senha_{uid}", None)
    st.session_state.pop("editando_senha", None)
    st.session_state.pop("editando_nome", None)


def _voltar_para_menu():
    limpar_edicao_perfil()
    st.session_state.tela = "menu"


def _abrir_estatisticas():
    limpar_edicao_perfil()
    st.session_state.tela = "estatisticas_usuario"


def _editar_nome(db, usuario):
    with st.form("editar_nome"):
        nome = st.text_input("Novo nome de usuário", value=usuario.display_name or "")
        salvar = st.form_submit_button("Salvar nome", type="primary")
    if not salvar:
        return
    if not nome.strip():
        st.error("Digite seu novo nome de usuário.")
        return

    try:
        with st.spinner("Salvando seu nome..."):
            atualizado = auth.update_user(usuario.uid, display_name=nome.strip())
            sincronizar_usuario(db, atualizado)
    except (ValueError, exceptions.FirebaseError):
        st.error("Não foi possível alterar o nome. Tente novamente.")
    else:
        st.session_state.editando_nome = False
        st.session_state.aviso_perfil = "Nome atualizado nas suas salas."
        st.rerun()


def _alterar_senha(usuario):
    with st.form("editar_senha", clear_on_submit=True):
        senha = st.text_input("Nova senha", type="password")
        confirmacao = st.text_input("Confirmar nova senha", type="password")
        salvar = st.form_submit_button("Salvar senha", type="primary")
    if not salvar:
        return
    if len(senha) < 6:
        st.error("A senha precisa ter pelo menos 6 caracteres.")
    elif senha != confirmacao:
        st.error("As senhas não coincidem.")
    else:
        try:
            with st.spinner("Alterando sua senha..."):
                auth.update_user(usuario.uid, password=senha)
        except (ValueError, exceptions.FirebaseError):
            st.error("Não foi possível alterar a senha. Tente novamente.")
        else:
            st.session_state.editando_senha = False
            st.session_state.aviso_perfil = "Senha alterada com sucesso."
            st.rerun()


def _mostrar_dados(db, usuario):
    aviso = st.session_state.pop("aviso_perfil", None)
    if aviso:
        st.success(aviso)

    # protege os campos do perfil antes de colocálos no html
    nome = escape(usuario.display_name or "Sem nome")
    email = escape(usuario.email or "Não cadastrado")
    esquerda, direita = st.columns([3, 1], vertical_alignment="center")
    esquerda.markdown(f'<h3 class="texto">Nome de usuário: {nome}</h3>', unsafe_allow_html=True)
    editando = st.session_state.get("editando_nome", False)
    if direita.button("Cancelar" if editando else "Alterar", key="alterar_nick_button"):
        st.session_state.editando_nome = not editando
        st.rerun()
    if editando:
        _editar_nome(db, usuario)

    st.markdown(f'<h3 class="texto">E-mail atual: {email}</h3>', unsafe_allow_html=True)

    st.markdown('<h3 class="texto">Minhas medalhas</h3>', unsafe_allow_html=True)
    try:
        with st.spinner("Carregando suas medalhas..."):
            dados = db.collection("usuarios").document(usuario.uid).get().to_dict() or {}
    except GoogleAPICallError:
        st.warning("Não foi possível consultar suas medalhas.")
    else:
        medalhas = totais_medalhas(dados)
        for coluna, (emoji, nome_medalha, campo) in zip(st.columns(3), MEDALHAS):
            total = escape(str(medalhas[campo]))
            coluna.markdown(f'<span class="texto">{emoji} {nome_medalha} <strong>{total}</strong></span>', unsafe_allow_html=True)

    esquerda, direita = st.columns([3, 1], vertical_alignment="center")
    esquerda.markdown('<h3 class="texto">Senha atual: ••••••••</h3>', unsafe_allow_html=True)
    editando_senha = st.session_state.get("editando_senha", False)
    if direita.button("Cancelar" if editando_senha else "Alterar", key="alterar_senha_button"):
        st.session_state.editando_senha = not editando_senha
        st.rerun()
    if editando_senha:
        _alterar_senha(usuario)

    esquerda, direita = st.columns([3, 1], vertical_alignment="center")
    esquerda.markdown('<h3 class="texto">Foto de perfil</h3>', unsafe_allow_html=True)
    direita.button("Alterar", key="alterar_foto_button")

    esquerda, direita = st.columns([3, 1], vertical_alignment="center")
    esquerda.markdown('<h3 class="texto">Alterar tema</h3>', unsafe_allow_html=True)
    temas = ("Escuro", "Claro")
    tema_atual = st.session_state.get("tema", "Escuro")
    direita.selectbox(
        "Escolha o tema",
        temas,
        index=temas.index(tema_atual),
        key="tema_widget",
        on_change=_salvar_tema,
        label_visibility="collapsed",
    )


def perfil(db):
    uid = st.session_state.uid
    _, centro, _ = st.columns([1, 2, 1], gap="large")
    with centro:
        with st.container(key="container1"):
            st.markdown('<h1 class="titulo">Seu perfil</h1>', text_alignment="center", unsafe_allow_html=True)
            try:
                with st.spinner("Carregando seu perfil..."):
                    usuario = auth.get_user(uid)
            except exceptions.FirebaseError:
                st.error("Não foi possível carregar seu perfil. Tente novamente.")
            else:
                if usuario.disabled:
                    st.error("Esta conta está desativada.")
                else:
                    _mostrar_dados(db, usuario)
                    st.button("Minhas estatísticas", on_click=_abrir_estatisticas)

        with st.container(horizontal=True, horizontal_alignment="distribute"):
            st.button("Voltar", key="voltar_button", on_click=_voltar_para_menu)
            st.button("Sair da conta", key="logout_button", on_click=solicitar_logout)
