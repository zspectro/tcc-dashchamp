from datetime import datetime, timezone

from google.cloud import firestore

from palpites_db import (
    PALPITES,
    colecao_palpites,
    em_prazo,
    listar_palpites_para_exclusao,
    obter_rodada,
    palpites_confirmados,
)
from usuarios import MEDALHAS, totais_medalhas


def _instante_entrada(dados):
    entrou_em = dados.get("entrouEm")
    if isinstance(entrou_em, datetime) and entrou_em.tzinfo is not None:
        return entrou_em
    return datetime.max.replace(tzinfo=timezone.utc)


def ordenar_participantes(participantes):
    return sorted(
        participantes.items(),
        key=lambda jogador: (-jogador[1].get("pontos", 0), _instante_entrada(jogador[1]), jogador[0]),
    )


@firestore.transactional
def sair_da_sala(transacao, sala_ref, uid):
    sala = sala_ref.get(transaction=transacao).to_dict()
    if sala is None:
        return "Sala não encontrada."
    if not em_prazo(sala.get("fechaEm"), datetime.now(timezone.utc)):
        return "O prazo para sair desta sala terminou."

    jogadores = {doc.id: doc for doc in sala_ref.collection("participantes").stream(transaction=transacao)}
    participante = jogadores.pop(uid, None)
    if participante is None:
        return "Você não participa desta sala."

    palpites = listar_palpites_para_exclusao(transacao, participante.reference)
    if not em_prazo(sala.get("fechaEm"), datetime.now(timezone.utc)):
        return "O prazo para sair desta sala terminou."

    for palpite in palpites:
        transacao.delete(palpite.reference)
    transacao.delete(participante.reference)
    if not jogadores:
        transacao.delete(sala_ref)
    else:
        alteracoes = {"totalParticipantes": len(jogadores)}
        if sala.get("donoUid") == uid:
            alteracoes["donoUid"] = min(
                jogadores, key=lambda id_: (_instante_entrada(jogadores[id_].to_dict()), id_)
            )
        transacao.update(sala_ref, alteracoes)
    return None


@firestore.transactional
def _encerrar_rodada(transacao, rodada_ref):
    rodada = rodada_ref.get(transaction=transacao).to_dict()
    if rodada is None:
        return None

    jogos = {doc.id: doc.to_dict() for doc in rodada_ref.collection("jogos").stream(transaction=transacao)}
    agora = datetime.now(timezone.utc)
    if not jogos or any(
        jogo.get("resultado") not in PALPITES
        or not isinstance(jogo.get("inicioEm"), datetime)
        or jogo["inicioEm"].tzinfo is None
        or jogo["inicioEm"] > agora
        for jogo in jogos.values()
    ):
        return None

    if not rodada.get("encerradaEm"):
        transacao.update(rodada_ref, {"aberta": "nao", "encerradaEm": firestore.SERVER_TIMESTAMP})
    return {jogo_id: jogo["resultado"] for jogo_id, jogo in jogos.items()}


def _pontos_finais(participante_ref, dados, palpites, resultados):
    pontos = dados.get("pontos", 0)
    if not palpites_confirmados(dados):
        return pontos

    colecao = colecao_palpites(participante_ref, dados)
    for palpite in palpites:
        if palpite.reference.parent != colecao:
            continue
        dados_palpite = palpite.to_dict()
        if dados_palpite.get("pontosRecebidos") is None and palpite.id in resultados:
            # Inclui pontos que ainda não foram gravados pela apuração.
            pontos += int(dados_palpite.get("palpite") == resultados[palpite.id])
    return pontos


@firestore.transactional
def _encerrar_sala(transacao, db, sala_ref, rodada_id, resultados):
    sala = sala_ref.get(transaction=transacao).to_dict()
    if sala is None or sala.get("rodadaId") != rodada_id:
        return False

    jogadores = list(sala_ref.collection("participantes").stream(transaction=transacao))
    classificacao = {}
    palpites_da_sala = []
    for jogador in jogadores:
        dados = jogador.to_dict()
        palpites = listar_palpites_para_exclusao(transacao, jogador.reference)
        palpites_da_sala.extend(palpites)
        dados["pontos"] = _pontos_finais(jogador.reference, dados, palpites, resultados)
        classificacao[jogador.id] = dados

    premiacoes = []
    for (_, _, campo), (uid, _) in zip(MEDALHAS, ordenar_participantes(classificacao)):
        perfil = db.collection("usuarios").document(uid)
        dados_perfil = perfil.get(transaction=transacao).to_dict() or {}
        medalhas = totais_medalhas(dados_perfil)
        medalhas[campo] += 1
        premiacoes.append((perfil, medalhas))

    # A exclusão da sala e a entrega das medalhas ocorrem no mesmo commit.
    for perfil, medalhas in premiacoes:
        transacao.set(perfil, medalhas, merge=True)
    for palpite in palpites_da_sala:
        transacao.delete(palpite.reference)
    for jogador in jogadores:
        transacao.delete(jogador.reference)
    transacao.delete(sala_ref)
    return True


def encerrar_rodadas(db, rodadas_apuradas=(), salas=None):
    if salas is None:
        salas = db.collection("salas").stream()

    agora = datetime.now(timezone.utc)
    rodadas = {rodada.id: rodada for rodada in rodadas_apuradas}
    referencias_rodadas = {}
    salas_por_rodada = {}
    for sala in salas:
        dados = sala.to_dict()
        if em_prazo(dados.get("fechaEm"), agora):
            continue
        rodada_id = dados.get("rodadaId")
        if rodada_id not in referencias_rodadas:
            referencias_rodadas[rodada_id] = rodadas.get(rodada_id) or obter_rodada(db, rodada_id)
        rodada = referencias_rodadas[rodada_id]
        if rodada is not None:
            rodadas[rodada.id] = rodada
            salas_por_rodada.setdefault(rodada.id, []).append((sala, rodada_id))

    encerradas = set()
    for rodada in rodadas.values():
        resultados = _encerrar_rodada(db.transaction(), rodada.reference)
        if resultados is None:
            continue
        for sala, rodada_id in salas_por_rodada.get(rodada.id, ()):
            if _encerrar_sala(db.transaction(), db, sala.reference, rodada_id, resultados):
                encerradas.add(sala.id)
    return encerradas
