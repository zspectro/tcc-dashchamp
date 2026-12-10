from html import escape
from io import BytesIO

import streamlit as st
from firebase_admin import auth, exceptions
from google.api_core.exceptions import GoogleAPICallError, GoogleAPIError
from PIL import Image, ImageOps

from sessoes import solicitar_logout
from usuarios import (
    MEDALHAS, obter_fotos_perfil, salvar_foto_perfil, sincronizar_usuario, totais_medalhas,
)


def limpar_edicao_perfil(uid=None):
    # limpa os dados temporários da edição ao trocar de tela ou conta
    if uid is not None:
        st.session_state.pop(f"codigo_senha_{uid}", None)
    st.session_state.pop("editando_senha", None)
    st.session_state.pop("editando_nome", None)
    st.session_state.pop("editando_foto", None)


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


def _preparar_foto(arquivo):
    with Image.open(arquivo, formats=("JPEG", "PNG", "WEBP")) as imagem:
        if imagem.width * imagem.height > 20_000_000:
            raise ValueError("imagem com mais de 20 megapixels")
        # ajusta a orientação e recorta a foto antes de gravar uma versão menor
        orientada = ImageOps.exif_transpose(imagem).convert("RGBA")
        foto = ImageOps.fit(orientada, (256, 256), Image.Resampling.LANCZOS)
        foto.info.clear()
        saida = BytesIO()
        foto.save(saida, format="PNG")
        return saida.getvalue()


def _editar_foto(db, uid):
    with st.form("editar_foto", enter_to_submit=False):
        arquivo = st.file_uploader("Nova foto", type=("jpg", "jpeg", "png", "webp"), max_upload_size=5)
        salvar = st.form_submit_button("Salvar foto", type="primary")
    if not salvar:
        return
    if arquivo is None:
        st.error("Escolha uma foto para salvar.")
        return

    try:
        foto = _preparar_foto(arquivo)
    except (Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        st.error("Escolha uma imagem JPG, PNG ou WebP válida com até 20 megapixels.")
        return

    try:
        with st.spinner("Salvando sua foto..."):
            salvar_foto_perfil(db, uid, foto)
    except GoogleAPIError:
        st.error("Não foi possível salvar a foto. Tente novamente.")
    else:
        st.session_state.editando_foto = False
        st.session_state.aviso_perfil = "Foto atualizada nas suas salas."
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
    foto = usuario.photo_url
    try:
        foto = obter_fotos_perfil(db, (usuario.uid,)).get(usuario.uid) or foto
    except GoogleAPIError:
        esquerda.warning("Não foi possível carregar sua foto.")
    if foto:
        esquerda.image(foto, width=80)
    else:
        esquerda.markdown(":material/account_circle:")

    editando_foto = st.session_state.get("editando_foto", False)
    if direita.button("Cancelar" if editando_foto else "Alterar", key="alterar_foto_button"):
        st.session_state.editando_foto = not editando_foto
        st.rerun()
    if editando_foto:
        _editar_foto(db, usuario.uid)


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
