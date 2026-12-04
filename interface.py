import streamlit as st
import requests
import firebase_admin
from firebase_admin import credentials, auth, exceptions
from google.api_core.exceptions import GoogleAPIError
from selenium.common.exceptions import WebDriverException
from codigos_email import confirmar_codigo_por_email, solicitar_codigo
from usuarios import sincronizar_usuario

from menu import mostrar_menu
from sobre import mostrar_sobre
from perfil import limpar_edicao_perfil, perfil
from salas import salas
from detalhes_sala import detalhes_sala
from palpites import mostrar_pagina_palpites
from apurar_palpites import apurar_palpites
from estatisticas import mostrar_estatisticas, registrar_atividade
from sessoes import concluir_alteracao_sessao, preparar_login, restaurar_sessao

if not firebase_admin._apps:
    cred = credentials.Certificate('serviceAccountKey.json')
    firebase_admin.initialize_app(cred)
    
from google.cloud import firestore

st.set_page_config(
    page_title="DashChamp",
    page_icon="⚽",
    layout="wide"
)

def _ir_para_autenticacao(tela):
    st.session_state.pop("codigo_cadastro", None)
    st.session_state.pop("admin_autenticado", None)
    limpar_edicao_perfil(st.session_state.get("uid"))
    st.session_state.tela = tela


concluir_alteracao_sessao()
sessao = restaurar_sessao()
if sessao:
    st.session_state.uid = sessao["uid"]
    if st.session_state.get("tela") in (None, "login", "cadastro"):
        st.session_state.tela = "menu"
elif not st.session_state.get("admin_autenticado"):
    st.session_state.pop("uid", None)
    if st.session_state.get("tela") not in ("login", "cadastro"):
        st.session_state.tela = "login"

tela_url = st.query_params.get("tela")
if tela_url in ("cadastro", "login"):
    del st.query_params["tela"]
    if not sessao:
        _ir_para_autenticacao(tela_url)

db = firestore.Client.from_service_account_json('serviceAccountKey.json')
if sessao:
    registrar_atividade(db, sessao["uid"])

if st.session_state.get("tema", "Escuro") == "Claro":
    fundo, botao_menu, icone_menu, botao_menu_hover = "#ffffff", "#e6f4e8", "#245b32", "#cee8d2"
else:
    fundo, botao_menu, icone_menu, botao_menu_hover = "#0e1117", "#244b32", "#d9f7de", "#31613f"

st.html(f"""
    <style>
        .stApp {{
            background-color: {fundo};
            --menu-botao: {botao_menu};
            --menu-icone: {icone_menu};
            --menu-botao-hover: {botao_menu_hover};
        }}
    </style>
""")

##resto do css
st.markdown(
    """
    <style>
        div.stButton > button {
            background-color: #4CAF50;
            color: white;
            border-radius: 10px;
            border: none;
            padding: 0.5rem 1.2rem;
            font-size: 16px;
            width: 200px;
            transition: background-color 0.2s ease, transform 0.2s ease;
        }
        
        
        .st-key-container1, .st-key-container2, .st-key-container3, .st-key-inside-container,
        .st-key-salas_criar, .st-key-salas_minhas, .st-key-salas_entrar {
            background-color: #f0f0f0;
            padding: 20px;
            border-radius: 15px;
        }

        :is(.st-key-salas_criar, .st-key-salas_minhas, .st-key-salas_entrar)
        :is([data-testid="stWidgetLabel"] p, [data-testid="stCaptionContainer"] p,
            .stRadio label p, .stMarkdown, [data-testid="stHeading"] h3) {
            color: #333333;
        }

        :is(.st-key-salas_criar, .st-key-salas_minhas, .st-key-salas_entrar) div.stButton > button {
            max-width: 100%;
        }
        
        .st-key.container1 {
            display: flex;
            justify-content: center;
        }

        .titulo {
            color: #333333 !important;
        }

        .titulo-branco {
            color: #f1eded !important;
        }
        
        .texto {
            color: #666666 !important;
            font-size: 14px;
        }
        
        .alterar {
            color: #0099ff !important;
            font-size: 14px;
        }
        
        .texto-menor {
            color: #666666 !important;
            font-size: 14px;
        }
        
        .texto-menor-jogos {
            color: #110d0d !important;
            font-size: 14px;
        }
        
        .st-key-alterar_nick_button button p{
            border-radius: 10px;
            font-size: 20px !important;
        }
        
        .st-key-alterar_nick_button button {

            color: #0099ff !important;
            background-color: #f0f0f0 !important;
            width: 130px !important;
            height: 50px  !important;
        }
        
        .st-key-alterar_foto_button button p{
            border-radius: 10px;
            font-size: 20px !important;
        }
        
        .st-key-alterar_foto_button button {
            color: #0099ff !important;
            background-color: #f0f0f0 !important;
            width: 130px !important;
            height: 50px  !important;
        }
        
        .st-key-alterar_senha_button button p{
            border-radius: 10px;
            font-size: 20px !important;
        }
        
        .st-key-alterar_senha_button button {
            color: #0099ff !important;
            background-color: #f0f0f0 !important;
            width: 130px !important;
            height: 50px  !important;
        }
        
        div.st-key-perfil_button button, div.st-key-sobre_button button {
            background-color: var(--menu-botao);
            color: var(--menu-icone);
            width: 44px;
            min-height: 44px;
            padding: 0;
            border-radius: 50%;
        }

        .st-key-perfil_button button [translate="no"], .st-key-sobre_button button [translate="no"] {
            color: var(--menu-icone);
        }

        .st-key-perfil_button button p, .st-key-sobre_button button p {
            position: absolute;
            width: 1px;
            height: 1px;
            overflow: hidden;
            clip-path: inset(50%);
        }

        .st-key-sala_button button, .st-key-voltar_button, .st-key-logout_button button button {
            width: 230px !important;
            height: 50px;
            background-color: #4CAF50;
            color: white;
        }
        
        .st-key-palpitar_button button {
            width: 280px !important;
            height: 70px;
            background-color: #4CAF50;
            color: white;
            font-size: 26px !important;
        }
        
        .st-key-palpitar_button button p {
            font-size: 26px !important;
        }
        
        .st-key-palpitar_button button:disabled {
            background-color: #dc2626;
        }
        
        .st-key-sala_button button p{
            border-radius: 10px;
            font-size: 26px !important;
        }
        
        .st-key-voltar_button button p{
            font-size: 22px !important;
        }
        
        .st-key-logout_button button p{
            font-size: 22px !important;
        }

        div.stButton > button:hover {
            background-color: #2d792f;
            transform: translateY(-1px);
        }

        div.st-key-perfil_button button:hover, div.st-key-sobre_button button:hover {
            background-color: var(--menu-botao-hover);
        }
    </style>
    """,
    unsafe_allow_html=True
)


if erro_sessao := st.session_state.pop("erro_sessao", None):
    st.error(erro_sessao)

def fazer_login(email, senha):
    api_key = "AIzaSyAm5WbhKJ47sOGcWRakVf03l_E2UKckrOM"

    url = (
        "https://identitytoolkit.googleapis.com/v1/"
        f"accounts:signInWithPassword?key={api_key}"
    )

    dados = {
        "email": email,
        "password": senha,
        "returnSecureToken": True
    }

    resposta = requests.post(url, json=dados, timeout=15)

    return resposta

if st.session_state.tela == "login":

    esquerda, centro, direita = st.columns([1, 1, 1])

    with centro:
        with st.container(
            border=True,
            horizontal_alignment="center",
        ):

            st.title(":blue[Dash]:green[Champ]", text_alignment="center")

            if st.session_state.pop("cadastro_concluido", False):
                st.success("Conta criada com sucesso! Entre com seu e-mail e sua senha.")

            email = st.text_input(
                "Email",
                placeholder="Digite seu email"
            )

            senha = st.text_input(
                "Senha",
                placeholder="Digite sua senha",
                type="password"
            )
            
            st.write(":blue[Esqueceu sua senha?]")
            
            
            st.button("Cadastre-se", on_click=_ir_para_autenticacao, args=("cadastro",))
            
            if st.button("Entrar"):
                # confere o acesso de administrador antes do login comum
                if email == "admin" and senha == "12345678":
                    # guarda o acesso e a tela para quando o streamlit rodar o app de novo
                    st.session_state.admin_autenticado = True
                    st.session_state.tela = "admin"
                    st.rerun()

                try:
                    with st.spinner("Entrando..."):
                        resposta = fazer_login(email.strip(), senha)
                        if resposta.ok:
                            preparar_login(resposta.json()["idToken"])
                except (requests.RequestException, exceptions.FirebaseError, ValueError, KeyError):
                    st.error("Não foi possível iniciar a sessão. Tente novamente.")
                else:
                    if resposta.ok:
                        st.rerun()
                    st.error("Email ou senha incorretos.")


elif st.session_state.tela == "cadastro":
    esquerda, centro, direita = st.columns([1, 1, 1])
    with centro:
        with st.container(border=True, width=400):
            st.title("Criar conta", text_alignment="center")
            chave = "codigo_cadastro"
            finalidade = "criar sua conta"
            desafio = st.session_state.get(chave)

            if desafio is None:
                with st.form("enviar_codigo_cadastro", border=False):
                    email = st.text_input("E-mail", autocomplete="email")
                    enviar = st.form_submit_button("Enviar código", type="primary")
                if enviar:
                    with st.spinner("Enviando o código..."):
                        enviado = solicitar_codigo(db, chave, email.strip(), finalidade)
                    if enviado:
                        st.rerun()
            elif confirmar_codigo_por_email(db, chave, finalidade):
                st.caption(f"E-mail confirmado: {desafio.email}")
                with st.form("concluir_cadastro", clear_on_submit=True):
                    nome = st.text_input("Nome de usuário")
                    senha = st.text_input("Nova senha", type="password")
                    confirmar_senha = st.text_input("Confirmar senha", type="password")
                    cadastrar = st.form_submit_button("Cadastrar", type="primary")
                if cadastrar:
                    if not nome.strip():
                        st.error("Digite seu nome de usuário.")
                    elif len(senha) < 6:
                        st.error("A senha precisa ter pelo menos 6 caracteres.")
                    elif senha != confirmar_senha:
                        st.error("As senhas não coincidem.")
                    elif desafio.expirado:
                        st.rerun()
                    else:
                        try:
                            with st.spinner("Criando sua conta..."):
                                user = auth.create_user(
                                    email=desafio.email,
                                    email_verified=True,
                                    password=senha,
                                    display_name=nome.strip(),
                                )
                                sincronizar_usuario(db, user)
                        except auth.EmailAlreadyExistsError:
                            st.error("Já há uma conta cadastrada com este e-mail.")
                        except (ValueError, exceptions.FirebaseError):
                            st.error("Não foi possível criar a conta. Confira os dados e tente novamente.")
                        else:
                            st.session_state.cadastro_concluido = True
                            _ir_para_autenticacao("login")
                            st.rerun()

            if desafio is not None:
                st.button("Usar outro e-mail", on_click=_ir_para_autenticacao, args=("cadastro",))
            st.button("Voltar para o login", on_click=_ir_para_autenticacao, args=("login",))
        
elif st.session_state.tela == "admin" and st.session_state.get("admin_autenticado", False):
    st.title("Administração")
    # só apura os jogos quando o administrador clica no botão
    if st.button("Atualizar jogos", type="primary"):
        try:
            with st.spinner("Buscando resultados e apurando os palpites..."):
                rodada, atualizados, corrigidos, salas_encerradas = apurar_palpites(db)
        except WebDriverException:
            st.error("Não foi possível carregar os jogos do ge. Tente novamente.")
        except GoogleAPIError:
            st.error("Não foi possível concluir a atualização no Firebase. Tente novamente.")
        except ValueError as erro:
            st.warning(str(erro))
        else:
            # o else só roda quando a apuração termina sem erro
            st.success(
                f"Rodada {rodada} · {atualizados} jogo(s) atualizado(s), "
                f"{corrigidos} palpite(s) apurado(s) e {salas_encerradas} sala(s) encerrada(s)."
            )
    mostrar_estatisticas(db)

elif st.session_state.tela == "menu":
    mostrar_menu()
elif st.session_state.tela == "sobre":
    mostrar_sobre()
elif st.session_state.tela == "perfil":
    perfil(db)
elif st.session_state.tela == "salas":
    with st.spinner("Carregando salas..."):
        salas(db, st.session_state.uid)
elif st.session_state.tela in ("detalhes_sala", "palpites"):
    sala_id = st.session_state.get("sala_id")
    if sala_id:
        if st.session_state.tela == "palpites":
            with st.spinner("Carregando palpites..."):
                mostrar_pagina_palpites(db, st.session_state.uid, sala_id)
        else:
            with st.spinner("Carregando a sala..."):
                detalhes_sala(db, st.session_state.uid, sala_id)
    else:
        st.error("ID da sala não encontrado.")
