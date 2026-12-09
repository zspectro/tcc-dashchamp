import hashlib
import logging
import os
import secrets
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage
from pathlib import Path
from time import monotonic

import streamlit as st
from dotenv import dotenv_values
from google.api_core.exceptions import GoogleAPIError
from google.cloud import firestore


VALIDADE_MINUTOS = 10
logger = logging.getLogger(__name__)


@dataclass
class CodigoEmail:
    email: str
    codigo: str
    expira_em: float
    tentativas: int = 5
    confirmado: bool = False

    @property
    def expirado(self):
        return monotonic() >= self.expira_em

    def conferir(self, entrada):
        if self.expirado or not self.tentativas or self.confirmado:
            return False
        if entrada.isascii() and secrets.compare_digest(self.codigo, entrada):
            self.codigo = ""
            self.confirmado = True
            return True
        self.tentativas -= 1
        return False


@firestore.transactional
def _reservar_envio(transacao, referencia):
    dados = referencia.get(transaction=transacao).to_dict() or {}
    agora = datetime.now(timezone.utc)
    inicio = dados.get("inicio_janela", agora)
    total = dados.get("total", 0)

    # limita os envios por endereço a um por minuto e cinco por hora
    if dados and agora - dados["ultimo_envio"] < timedelta(minutes=1):
        return "Aguarde um minuto entre os envios para este e-mail."
    if agora - inicio >= timedelta(hours=1):
        inicio, total = agora, 0
    if total >= 5:
        return "Limite de envios atingido. Tente novamente mais tarde."

    transacao.set(referencia, {"inicio_janela": inicio, "ultimo_envio": agora, "total": total + 1})
    return None


def _enviar_mensagem(servidor, porta, usuario, senha, mensagem):
    contexto = ssl.create_default_context()
    # na porta 465 a conexão já começa protegida por tls
    if porta == 465:
        conexao = smtplib.SMTP_SSL(servidor, porta, timeout=10, context=contexto)
    else:
        conexao = smtplib.SMTP(servidor, porta, timeout=10)

    with conexao:
        if porta != 465:
            conexao.starttls(context=contexto)
        conexao.login(usuario, senha)
        conexao.send_message(mensagem)


def solicitar_codigo(db, chave, email, finalidade):
    try:
        destino = Address(addr_spec=email)
        if not destino.username or not destino.domain:
            raise ValueError("Endereço incompleto")
    except (ValueError, HeaderParseError):
        st.error("Digite um endereço de e-mail válido.")
        return False

    configuracao_local = dotenv_values(Path(__file__).with_name(".env"))

    def configuracao(nome, padrao=None):
        return configuracao_local.get(nome) or os.getenv(nome) or padrao

    servidor = configuracao("SMTP_HOST")
    usuario = configuracao("SMTP_USER")
    senha = configuracao("SMTP_PASSWORD")
    remetente = configuracao("SMTP_FROM", usuario)
    if not all((servidor, usuario, senha)):
        st.error("O envio de códigos por e-mail ainda precisa ser configurado.")
        return False
    if servidor.casefold() == "smtp.gmail.com":
        senha = "".join(senha.split())

    try:
        porta = int(configuracao("SMTP_PORT", "587"))
        if not 1 <= porta <= 65535:
            raise ValueError("Porta inválida")

        codigo = f"{secrets.randbelow(10_000):04d}"
        mensagem = EmailMessage()
        mensagem["From"] = remetente
        mensagem["To"] = destino
        mensagem["Subject"] = f"DashChamp · Código para {finalidade}"
        mensagem.set_content(
            f"Use o código {codigo} para {finalidade} no DashChamp.\n\n"
            f"Ele é válido por {VALIDADE_MINUTOS} minutos. "
            "Se você não fez esta solicitação, ignore este e-mail.\n"
        )

        # usa um hash do endereço para identificar o limite no banco
        identificador = hashlib.sha256(destino.addr_spec.casefold().encode()).hexdigest()
        referencia = db.collection("limites_codigo_email").document(identificador)
        erro = _reservar_envio(db.transaction(), referencia)
        if erro:
            st.warning(erro)
            return False

        _enviar_mensagem(servidor, porta, usuario, senha, mensagem)
    except (OSError, ValueError, GoogleAPIError) as erro:
        logger.warning("Falha no envio de código por e-mail (%s)", type(erro).__name__)
        st.error("Não foi possível enviar o código. Tente novamente em instantes.")
        return False

    # guarda o código na sessão apenas depois que o email é enviado
    st.session_state[chave] = CodigoEmail(email, codigo, monotonic() + VALIDADE_MINUTOS * 60)
    return True


def confirmar_codigo_por_email(db, chave, finalidade):
    desafio = st.session_state[chave]
    if desafio.expirado:
        st.warning("O código expirou. Solicite um novo código.")
    elif desafio.confirmado:
        return True
    elif desafio.tentativas:
        st.caption(f"Enviamos um código para {desafio.email}. Ele é válido por {VALIDADE_MINUTOS} minutos.")
        with st.form(f"form_{chave}", clear_on_submit=True):
            entrada = st.text_input("Código de 4 dígitos", max_chars=4, autocomplete="one-time-code")
            confirmar = st.form_submit_button("Confirmar código", type="primary")
        if confirmar:
            if desafio.conferir(entrada.strip()):
                st.rerun()
            if desafio.tentativas:
                st.error(f"Código inválido. Tentativas restantes: {desafio.tentativas}.")
            else:
                st.error("Limite de tentativas atingido. Solicite um novo código.")
    else:
        st.warning("Limite de tentativas atingido. Solicite um novo código.")

    if st.button("Reenviar código", key=f"reenviar_{chave}"):
        with st.spinner("Reenviando o código..."):
            enviado = solicitar_codigo(db, chave, desafio.email, finalidade)
        if enviado:
            st.rerun()
    return False
