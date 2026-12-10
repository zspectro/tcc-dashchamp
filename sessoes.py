from datetime import timedelta
from secrets import token_urlsafe
from threading import Lock
from time import monotonic, time

import streamlit as st
from firebase_admin import auth, exceptions


COOKIE_SESSAO = "dashchamp_sessao"
DURACAO_SESSAO = timedelta(days=7)
ROTA_SESSAO = "sessao"
_VALIDADE_TICKET = 60


@st.cache_resource(show_spinner=False)
def _tickets():
    # compartilha os tickets entre o streamlit e a rota que grava o cookie
    return {}, Lock()


def preparar_login(id_token):
    cookie = auth.create_session_cookie(id_token, expires_in=DURACAO_SESSAO)
    chave = token_urlsafe(32)
    tickets, lock = _tickets()
    with lock:
        agora = monotonic()
        for expirado in [chave for chave, (_, limite) in tickets.items() if limite <= agora]:
            del tickets[expirado]
        tickets[chave] = (cookie, agora + _VALIDADE_TICKET)
    st.session_state.alteracao_sessao = {"acao": "entrar", "chave": chave}


def consumir_ticket(chave):
    if not isinstance(chave, str) or len(chave) != 43:
        return None
    tickets, lock = _tickets()
    with lock:
        # retira o ticket ao ler para que ele só possa ser usado uma vez
        registro = tickets.pop(chave, None)
    if registro and registro[1] > monotonic():
        return registro[0]
    return None


def restaurar_sessao():
    cookie = st.context.cookies.get(COOKIE_SESSAO)
    if not cookie:
        return None

    agora = time()
    sessao = st.session_state.get("sessao_verificada")
    # reutiliza por até cinco minutos a verificação de uma sessão válida
    if sessao and sessao["exp"] > agora and sessao["conferida_em"] + 300 > agora:
        return sessao

    try:
        with st.spinner("Restaurando sua sessão..."):
            sessao = auth.verify_session_cookie(cookie, check_revoked=True)
    except (ValueError, exceptions.FirebaseError):
        st.session_state.pop("sessao_verificada", None)
        return None

    sessao["conferida_em"] = agora
    st.session_state.sessao_verificada = sessao
    return sessao


def solicitar_logout():
    st.session_state.alteracao_sessao = {"acao": "sair"}


# pede ao navegador para atualizar o cookie e recarregar o app
_ALTERAR_COOKIE = st.components.v2.component(
    "dashchamp_alterar_cookie",
    html='<p id="status" role="status"></p>',
    css="""
        #status { display: flex; align-items: center; gap: .65rem; }
        #status[data-carregando]::before {
            content: "";
            width: 1rem;
            height: 1rem;
            border: 2px solid currentColor;
            border-right-color: transparent;
            border-radius: 50%;
            animation: girar .8s linear infinite;
        }
        @keyframes girar { to { transform: rotate(360deg); } }
    """,
    js="""
        export default function ({ data, parentElement, setTriggerValue }) {
            const status = parentElement.querySelector("#status")
            if (status.hasAttribute("data-carregando")) return

            status.setAttribute("data-carregando", "")
            status.textContent = data.acao === "sair" ? "Saindo..." : "Abrindo sua sessão..."
            const rota = new URL(data.rota, window.location.href)
            fetch(rota, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                credentials: "same-origin",
                body: JSON.stringify({ acao: data.acao, chave: data.chave }),
            }).then(resposta => {
                if (!resposta.ok) throw new Error("Falha na sessão")
                const destino = new URL("./", rota)
                const tema = new URLSearchParams(window.location.search).get("tema")
                if (tema) destino.searchParams.set("tema", tema)
                window.location.replace(destino)
            }).catch(() => {
                status.removeAttribute("data-carregando")
                setTriggerValue("falhou", true)
            })
        }
    """,
)


def concluir_alteracao_sessao():
    alteracao = st.session_state.get("alteracao_sessao")
    if not alteracao:
        return

    resultado = _ALTERAR_COOKIE(
        data={**alteracao, "rota": ROTA_SESSAO},
        key="alterar_cookie_sessao",
        on_falhou_change=lambda: None,
    )
    if resultado.falhou:
        st.session_state.pop("alteracao_sessao", None)
        st.session_state.erro_sessao = "Não foi possível atualizar a sessão. Tente novamente."
        st.rerun()
    st.stop()
