import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import streamlit as st
from firebase_admin import auth, exceptions
from google.api_core.exceptions import AlreadyExists, GoogleAPIError
from google.cloud.firestore_v1.base_query import FieldFilter


logger = logging.getLogger(__name__)
FUSO_BRASILIA = ZoneInfo("America/Sao_Paulo")
DIAS_HISTORICO = 7
ATIVIDADE_DIARIA = "atividade_diaria"


def registrar_atividade(db, uid):
    hoje = datetime.now(FUSO_BRASILIA).date()
    dia = hoje.isoformat()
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
    for sala in db.collection("salas").select(["totalParticipantes"]).stream(timeout=5):
        total = sala.to_dict().get("totalParticipantes")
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
            help="Média de participantes nas salas existentes. Sem salas, a média fica indisponível.",
            border=True,
        )

    with st.container(border=True):
        st.markdown("**Usuários ativos por dia nos últimos 7 dias**")
        st.bar_chart(atividade, x="Dia", y="Usuários ativos", sort=False, height=250)
        st.caption(
            "Contagem de contas únicas por dia, no horário de Brasília. "
            "O histórico começa com a ativação da coleta."
        )
