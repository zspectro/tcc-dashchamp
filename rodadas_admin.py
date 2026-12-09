from datetime import datetime, timedelta

import streamlit as st
from google.api_core.exceptions import GoogleAPIError
from google.cloud import firestore
from selenium.common.exceptions import WebDriverException

from apurar_palpites import apurar_palpites, apurar_rodada_manual
from estatisticas import FUSO_BRASILIA, mostrar_estatisticas
from palpites_db import PALPITES, rotulo_rodada
from salas_db import consulta_salas_da_rodada


def criar_rodada_teste(db, numero, jogos):
    if len(jogos) != 10:
        raise ValueError("Cadastre os 10 jogos da rodada.")
    for indice, jogo in enumerate(jogos, start=1):
        mandante, visitante = jogo["mandante"], jogo["visitante"]
        if not mandante or not visitante or jogo["inicioEm"] is None:
            raise ValueError(f"Preencha os times, a data e o horário do jogo {indice}.")
        if mandante.casefold() == visitante.casefold():
            raise ValueError(f"Escolha dois times diferentes para o jogo {indice}.")

    rodada = db.collection("rodadas").document()
    inicio = min(jogo["inicioEm"] for jogo in jogos)
    # grava a rodada e os dez jogos de uma vez
    lote = db.batch()
    lote.create(rodada, {"numero": numero, "temporada": inicio.year, "aberta": "sim", "teste": True})
    for indice, jogo in enumerate(jogos, start=1):
        lote.create(rodada.collection("jogos").document(f"jogo-{indice:02}"), {**jogo, "resultado": None})
    lote.commit()
    return rodada.id


@firestore.transactional
def remover_rodada(transacao, db, rodada_ref):
    rodada = rodada_ref.get(transaction=transacao)
    if not rodada.exists:
        raise ValueError("Rodada não encontrada.")

    # preserva os jogos quando há salas vinculadas à rodada
    salas = consulta_salas_da_rodada(db, rodada, transacao).limit(1)
    if next(salas.stream(transaction=transacao), None) is not None:
        transacao.update(rodada_ref, {"aberta": "nao", "removidaEm": firestore.SERVER_TIMESTAMP})
        return True

    jogos = list(rodada_ref.collection("jogos").stream(transaction=transacao))
    for jogo in jogos:
        transacao.delete(jogo.reference)
    transacao.delete(rodada_ref)
    return False


def _mostrar_cadastro(db):
    st.caption("Use o horário de Brasília. Para abrir salas e receber palpites, marque os jogos para o futuro.")
    horario_padrao = (datetime.now(FUSO_BRASILIA) + timedelta(hours=1)).replace(second=0, microsecond=0)
    with st.form("cadastrar_rodada", enter_to_submit=False):
        numero = st.number_input("Número da rodada", min_value=1, value=39, step=1)
        jogos = []
        for indice in range(1, 11):
            st.markdown(f"**Jogo {indice}**")
            casa, fora, dia, hora = st.columns(4)
            mandante = casa.text_input("Mandante", key=f"mandante_{indice}").strip()
            visitante = fora.text_input("Visitante", key=f"visitante_{indice}").strip()
            data = dia.date_input("Data", value=horario_padrao.date(), format="DD/MM/YYYY", key=f"data_jogo_{indice}")
            horario = hora.time_input("Horário", value=horario_padrao.time(), step=60, key=f"hora_jogo_{indice}")
            inicio = datetime.combine(data, horario, FUSO_BRASILIA) if data and horario is not None else None
            jogos.append({"mandante": mandante, "visitante": visitante, "inicioEm": inicio})
        salvar = st.form_submit_button("Cadastrar rodada de teste", type="primary")
    if salvar:
        try:
            rodada_id = criar_rodada_teste(db, numero, jogos)
        except ValueError as erro:
            st.warning(str(erro))
        except GoogleAPIError:
            st.error("Não foi possível cadastrar a rodada no Firebase. Tente novamente.")
        else:
            st.success(f"{rotulo_rodada(rodada_id, {'numero': numero, 'teste': True})} cadastrada com 10 jogos.")


def _selecionar_rodada(db, chave, incluir_removidas=False):
    try:
        rodadas = {
            doc.id: doc for doc in db.collection("rodadas").stream()
            if incluir_removidas or not doc.to_dict().get("removidaEm")
        }
    except GoogleAPIError:
        st.error("Não foi possível carregar as rodadas do Firebase.")
        return None
    if not rodadas:
        st.info("Nenhuma rodada disponível.")
        return None

    rotulos = {}
    for rodada_id, rodada in rodadas.items():
        dados = rodada.to_dict()
        rotulo = rotulo_rodada(rodada_id, dados)
        if dados.get("temporada"):
            rotulo += f" · {dados['temporada']}"
        if dados.get("removidaEm"):
            rotulo += " · Removida"
        elif dados.get("encerradaEm"):
            rotulo += " · Encerrada"
        rotulos[rodada_id] = rotulo
    rodada_id = st.selectbox("Rodada", sorted(rodadas, key=rotulos.__getitem__), format_func=rotulos.__getitem__, key=chave)
    return rodadas[rodada_id]


def _mostrar_apuracao(db):
    if st.button("Atualizar jogos pelo GE"):
        try:
            with st.spinner("Buscando resultados e apurando os palpites..."):
                rodada, atualizados, corrigidos, encerradas = apurar_palpites(db)
        except WebDriverException:
            st.error("Não foi possível carregar os jogos do GE. Tente novamente.")
        except GoogleAPIError:
            st.error("Não foi possível concluir a atualização no Firebase. Tente novamente.")
        except ValueError as erro:
            st.warning(str(erro))
        else:
            st.success(f"Rodada {rodada} · {atualizados} jogo(s), {corrigidos} palpite(s) e {encerradas} sala(s) encerrada(s).")

    st.subheader("Apuração manual")
    # inclui rodadas removidas porque elas ainda podem ter salas a apurar
    rodada = _selecionar_rodada(db, "rodada_para_apurar", incluir_removidas=True)
    if rodada is None:
        return
    try:
        jogos = list(rodada.reference.collection("jogos").stream())
    except GoogleAPIError:
        st.error("Não foi possível carregar os jogos da rodada.")
        return
    if not jogos:
        st.info("Esta rodada não tem jogos cadastrados.")
        return

    if rodada.to_dict().get("teste"):
        st.caption("A apuração encerra a rodada de teste e suas salas imediatamente.")
    with st.form(f"apurar_rodada_{rodada.id}", enter_to_submit=False):
        resultados = {}
        for jogo in jogos:
            dados = jogo.to_dict()
            mandante, visitante = dados["mandante"], dados["visitante"]
            opcoes = {"mandante": f"Vitória de {mandante}", "empate": "Empate", "visitante": f"Vitória de {visitante}"}
            atual = dados.get("resultado")
            inicio = dados.get("inicioEm")
            horario = inicio.astimezone(FUSO_BRASILIA).strftime("%d/%m às %H:%M") if isinstance(inicio, datetime) else None
            resultados[jogo.id] = st.selectbox(
                f"{mandante} × {visitante}", PALPITES, format_func=opcoes.__getitem__,
                index=PALPITES.index(atual) if atual in PALPITES else None,
                disabled=atual in PALPITES, key=f"resultado_{rodada.id}_{jogo.id}",
                placeholder="Selecione o resultado",
                help=horario,
            )
        apurar = st.form_submit_button("Publicar resultados e apurar", type="primary")
    if apurar:
        try:
            with st.spinner("Apurando a rodada e encerrando suas salas..."):
                jogos_atualizados, salas_encerradas = apurar_rodada_manual(db, rodada.reference, resultados)
        except ValueError as erro:
            st.warning(str(erro))
        except GoogleAPIError:
            st.error("Não foi possível concluir a apuração no Firebase. Tente novamente.")
        else:
            st.success(f"Apuração concluída · {jogos_atualizados} jogo(s) atualizado(s) e {salas_encerradas} sala(s) encerrada(s).")


def _mostrar_remocao(db):
    aviso = st.session_state.pop("rodada_removida", None)
    if aviso:
        st.success(aviso)
    rodada = _selecionar_rodada(db, "rodada_para_remover")
    if rodada is None:
        return

    st.caption("Rodadas com salas vinculadas saem do cadastro de novas salas e mantêm os jogos para consulta e apuração.")
    with st.form(f"remover_rodada_{rodada.id}", enter_to_submit=False):
        confirmou = st.checkbox("Confirmo a remoção desta rodada")
        remover = st.form_submit_button("Remover rodada")
    if not remover:
        return
    if not confirmou:
        st.warning("Marque a confirmação para remover a rodada.")
        return
    try:
        preservada = remover_rodada(db.transaction(), db, rodada.reference)
    except ValueError as erro:
        st.warning(str(erro))
    except GoogleAPIError:
        st.error("Não foi possível remover a rodada no Firebase. Tente novamente.")
    else:
        st.session_state.rodada_removida = (
            "Rodada removida da lista. As salas vinculadas e seus jogos foram preservados."
            if preservada else "Rodada e jogos removidos."
        )
        st.rerun()


def mostrar_painel_administrador(db):
    st.title("Administração")
    
    # mantém a cor das abas em todos os estados
    st.markdown(
        """
        <style>
            /* texto das abas sempre verde */
            .st-key-aba_admin_rodadas [data-testid="stTab"],
            .st-key-aba_admin_rodadas [data-testid="stTab"] *,
            .st-key-aba_admin_rodadas [role="tab"],
            .st-key-aba_admin_rodadas [role="tab"] *{
            color: #1B8A3A !important;
            }
            .st-key-aba_admin_rodadas [data-testid="stTab"] p{
            font-size: 13px;
            }
            /* linha da aba selecionada: qualquer elemento da lista
                de abas que NÃO seja uma aba */
            .st-key-aba_admin_rodadas [role="tablist"] > :not([role="tab"]) {
            background-color: #1B8A3A !important;
            }
            .st-key-aba_admin_rodadas [data-testid="stTab"][aria-selected="true"]::after {
            background-color: #1B8A3A !important;
            }
        </style>
        """,
        unsafe_allow_html=True,
    )
    
    abas = st.tabs(
        ["Cadastrar rodada", "Apurar rodada", "Remover rodada", "Estatísticas"],
        key="aba_admin_rodadas", on_change="rerun",
    )
    # carrega apenas o conteúdo da aba aberta
    for aba, mostrar in zip(abas, (_mostrar_cadastro, _mostrar_apuracao, _mostrar_remocao, mostrar_estatisticas)):
        if aba.open:
            with aba:
                mostrar(db)
