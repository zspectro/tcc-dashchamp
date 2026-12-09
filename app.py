from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st
from starlette.responses import Response
from starlette.routing import Route

from sessoes import COOKIE_SESSAO, DURACAO_SESSAO, ROTA_SESSAO, consumir_ticket


async def atualizar_cookie(request):
    # aceita apenas pedidos em json vindos do próprio app
    origem = urlsplit(request.headers.get("origin", ""))
    if (
        origem.netloc != request.url.netloc
        or request.headers.get("sec-fetch-site") not in (None, "same-origin")
        or request.headers.get("content-type", "").split(";", 1)[0] != "application/json"
    ):
        return Response(status_code=403)

    try:
        dados = await request.json()
    except ValueError:
        return Response(status_code=400)
    if not isinstance(dados, dict):
        return Response(status_code=400)

    resposta = Response(status_code=204, headers={"Cache-Control": "no-store"})
    # mantém o cookie no caminho do app inclusive se ele estiver em um subdiretório
    caminho = request.url.path.rsplit("/", 1)[0] + "/"
    seguro = request.url.scheme == "https"

    if dados.get("acao") == "sair":
        resposta.delete_cookie(COOKIE_SESSAO, path=caminho, httponly=True, secure=seguro)
    elif dados.get("acao") == "entrar":
        # troca o ticket de login pelo cookie de sessão
        cookie = consumir_ticket(dados.get("chave"))
        if not cookie:
            return Response(status_code=401)

        resposta.set_cookie(
            COOKIE_SESSAO, cookie, max_age=int(DURACAO_SESSAO.total_seconds()),
            path=caminho, httponly=True, secure=seguro, samesite="lax",
        )
    else:
        return Response(status_code=400)
    return resposta


# carrega a interface do streamlit e registra a rota de sessão
app = st.App(
    str(Path(__file__).with_name("interface.py")),
    routes=[Route(f"/{ROTA_SESSAO}", atualizar_cookie, methods=["POST"])],
)
