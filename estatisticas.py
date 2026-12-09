import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import streamlit as st
from firebase_admin import auth, exceptions
from google.api_core.exceptions import AlreadyExists, GoogleAPIError
from google.cloud.firestore_v1.base_query import FieldFilter

from palpites_db import colecao_palpites, palpites_confirmados
from salas_db import obter_participacoes


logger = logging.getLogger(__name__)
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")
DIAS_HISTORICO = 7
ATIVIDADE_DIARIA = "atividade_diaria"


def registrar_atividade(db, uid):
    hoje = datetime.now(FUSO_BRASILIA).date()
    dia = hoje.isoformat()
    # usa um registro por usuário e por dia para evitar contagens repetidas
    registro = f"{dia}_{uid}"
    if st.session_state.get("atividade_registrada") == registro:
        return

    referencia = db.collection(ATIVIDADE_DIARIA).document(registro)
    expira_em = datetime.combine(
        hoje + timedelta(days=DIAS_HISTORICO), time.min, FUSO_BRASILIA
    )
    try:
        referencia.create({"dia": dia, "expiraEm": expira_em}, retry=None, timeout=3)
    except AlreadyExists:
        pass
    except GoogleAPIError as erro:
        logger.warning("Falha ao registrar atividade diária (%s)", type(erro).__name__)
        return
    st.session_state.atividade_registrada = registro


def _contar(consulta):
    return consulta.count().get(timeout=5)[0][0].value


def _media_por_sala(db):
    totais = []
    salas = db.collection("salas").select(["totalParticipantes", "encerradaEm"])
    for sala in salas.stream(timeout=5):
        dados = sala.to_dict()
        if dados.get("encerradaEm"):
            continue
        total = dados.get("totalParticipantes")
        if type(total) is not int or total < 0:
            total = _contar(sala.reference.collection("participantes"))
        totais.append(total)
    return sum(totais) / len(totais) if totais else None


@st.cache_data(ttl=60, max_entries=2, show_spinner=False)
def _consultar_estatisticas(_db, hoje):
    total_usuarios = sum(1 for _ in auth.list_users().iterate_all())
    media = _media_por_sala(_db)
    atividade = _db.collection(ATIVIDADE_DIARIA)
    dias = [hoje - timedelta(days=n) for n in reversed(range(DIAS_HISTORICO))]
    ativos = [
        _contar(atividade.where(filter=FieldFilter("dia", "==", dia.isoformat())))
        for dia in dias
    ]
    return total_usuarios, media, {
        "Dia": [dia.strftime("%d/%m") for dia in dias],
        "Usuários ativos": ativos,
    }


def mostrar_estatisticas(db):
    st.subheader("Estatísticas")
    hoje = datetime.now(FUSO_BRASILIA).date()
    try:
        with st.spinner("Carregando estatísticas..."):
            total_usuarios, media, atividade = _consultar_estatisticas(db, hoje)
    except (exceptions.FirebaseError, GoogleAPIError) as erro:
        logger.warning("Falha ao consultar estatísticas (%s)", type(erro).__name__)
        st.warning("Não foi possível carregar as estatísticas. Tente novamente em instantes.")
        return

    with st.container(horizontal=True):
        st.metric("Total de usuários", total_usuarios, border=True)
        st.metric(
            "Média de usuários por sala",
            f"{media:.1f}".replace(".", ",") if media is not None else "—",
            help="Média de participantes nas salas em andamento.",
            border=True,
        )

    with st.container(border=True):
        st.markdown("**Usuários ativos por dia nos últimos 7 dias**")
        st.bar_chart(atividade, x="Dia", y="Usuários ativos", sort=False, height=250)
        st.caption(
            "Contagem de contas únicas por dia, no horário de Brasília. "
            "O histórico começa com a ativação da coleta."
        )


def consultar_estatisticas_usuario(db, uid):
    salas = db.collection("salas").select([]).stream()
    participacoes = obter_participacoes(db, salas, uid)
    total_palpites = acertos = erros = 0
    for participante in participacoes.values():
        dados = participante.to_dict()
        if not palpites_confirmados(dados):
            continue
        palpites = colecao_palpites(participante.reference, dados)
        for palpite in palpites.select(["pontosRecebidos"]).stream():
            total_palpites += 1
            pontos = palpite.to_dict().get("pontosRecebidos")
            if pontos is not None:
                if pontos > 0:
                    acertos += 1
                else:
                    erros += 1
    return len(participacoes), total_palpites, acertos, erros


def _voltar_para_perfil():
    st.session_state.tela = "perfil"


def mostrar_estatisticas_usuario(db, uid):
    st.title("Minhas estatísticas")
    st.button("Voltar ao perfil", on_click=_voltar_para_perfil)
    try:
        with st.spinner("Carregando suas estatísticas..."):
            salas, palpites, acertos, erros = consultar_estatisticas_usuario(db, uid)
    except GoogleAPIError:
        st.warning("Não foi possível carregar suas estatísticas. Tente novamente.")
        return

    # calcula os percentuais apenas sobre os palpites já apurados
    apurados = acertos + erros
    percentual_acertos = acertos / apurados if apurados else 0
    percentual_erros = erros / apurados if apurados else 0
    with st.container(horizontal=True):
        st.metric("Salas em que participei", salas, border=True)
        st.metric("Palpites feitos", palpites, border=True)
        st.metric("Acertos", acertos, border=True)
        st.metric("Erros", erros, border=True)
    with st.container(horizontal=True):
        st.metric("Percentual de acertos", f"{percentual_acertos:.1%}".replace(".", ","), border=True)
        st.metric("Percentual de erros", f"{percentual_erros:.1%}".replace(".", ","), border=True)
    st.caption("Os percentuais consideram os palpites já apurados.")


@st.cache_data(ttl=30, max_entries=2, show_spinner=False)
def consultar_ranking_global(_db):
    totais = {}
    nomes = {}
    participantes = _db.collection_group("participantes").select(["nome", "pontos"])
    for participante in participantes.stream():
        dados = participante.to_dict()
        uid = participante.id
        totais[uid] = totais.get(uid, 0) + dados.get("pontos", 0)
        if dados.get("nome"):
            nomes[uid] = dados["nome"]

    # busca os nomes atualizados só para quem ficou entre os dez primeiros
    melhores = sorted(totais, key=lambda uid: (-totais[uid], uid))[:10]
    if not melhores:
        return []

    perfis = [_db.collection("usuarios").document(uid) for uid in melhores]
    for perfil in _db.get_all(perfis, field_paths=["nome"]):
        nome = (perfil.to_dict() or {}).get("nome")
        if nome:
            nomes[perfil.id] = nome

    return [
        {"Posição": posicao, "Usuário": nomes.get(uid, "Sem nome"), "Pontos": totais[uid]}
        for posicao, uid in enumerate(melhores, start=1)
    ]
