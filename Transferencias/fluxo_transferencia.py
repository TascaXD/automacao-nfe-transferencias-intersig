"""Orquestrador ponta a ponta: Gerenciador de Faturamentos + SKUs extras → Orçamento gravado."""
from dataclasses import dataclass

from busca_automatica import buscar as buscar_padrao
from orcamento import ItemOrcamento, gerar_orcamento, montar_plano
from solicitacoes import Solicitacoes, consolidar, formatar


@dataclass(frozen=True)
class ResultadoTransferencia:
    etapa: str
    sucesso: bool
    numero_orcamento: str
    relatorio: str
    pendencias: tuple[str, ...] = ()
    itens: tuple[ItemOrcamento, ...] = ()


def _formatar_itens(itens: tuple[ItemOrcamento, ...]) -> str:
    linhas = []
    for item in itens:
        origem = 'NF (verifica último custo)' if item.verificar_custo else 'Manual (sem checagem de custo NF)'
        linhas.append(f'- SKU {item.sku} | Qtd: {formatar(item.quantidade)} | {origem}')
    return '\n'.join(linhas)


def executar_transferencia(
    app,
    inicio: str,
    fim: str,
    *,
    banco=None,
    driver_orcamento=None,
    executar_busca=None,
    progresso=lambda _: None,
    interrompido=lambda: False,
    gravar: bool = True,
    vendedores_confirmados=(),
) -> ResultadoTransferencia:
    """Executa Etapa 1 + Consolidação manual + Etapa 2 (criação e gravação do orçamento)."""
    def checar_parada():
        if interrompido():
            raise ValueError('Transferência interrompida pelo operador.')

    checar_parada()
    progresso('Etapa 1/2: Lendo Gerenciador de Faturamentos…')
    func_busca = executar_busca or buscar_padrao
    busca = func_busca(
        app,
        inicio,
        fim,
        progresso=progresso,
        interrompido=interrompido,
        vendedores_confirmados=vendedores_confirmados,
    )

    if 'Resultado parcial' in busca.resumo:
        return ResultadoTransferencia(
            etapa='IDENTIFICACAO',
            sucesso=False,
            numero_orcamento='',
            relatorio=busca.relatorio,
            pendencias=(busca.resumo,),
            itens=(),
        )

    checar_parada()
    progresso('Consolidando produtos das NFs com outros SKUs adicionados…')
    repositorio = Solicitacoes() if banco is None else banco
    manuais = repositorio.list()
    consolidados = consolidar(busca.compras, manuais)

    if not consolidados:
        return ResultadoTransferencia(
            etapa='CONSOLIDACAO',
            sucesso=False,
            numero_orcamento='',
            relatorio=busca.relatorio + '\n\nNenhum item encontrado nas NFs nem nos SKUs extras.',
            pendencias=('Nenhum produto para transferir.',),
            itens=(),
        )

    plano = montar_plano(consolidados)

    if driver_orcamento is None:
        try:
            from orcamento_remoto import DriverOrcamento
            driver_orcamento = DriverOrcamento(app)
        except ImportError:
            relatorio = (
                busca.relatorio
                + '\n\nITENS PRONTOS PARA O ORÇAMENTO:\n'
                + _formatar_itens(plano.itens)
                + '\n\nPendente: mapear a tela de Orçamentos (orcamento_remoto.py) para gravar automaticamente.'
            )
            return ResultadoTransferencia(
                etapa='DRIVER_PENDENTE',
                sucesso=False,
                numero_orcamento='',
                relatorio=relatorio,
                pendencias=('Módulo de tela orcamento_remoto.py ainda não implementado.',),
                itens=plano.itens,
            )

    checar_parada()
    progresso('Etapa 2/2: Criando e gravando orçamento no INTERSIG…')
    res = gerar_orcamento(
        driver_orcamento,
        plano,
        gravar=gravar,
        progresso=progresso,
        interrompido=interrompido,
    )

    sucesso = bool(res['gravado'] if gravar else res['conferido'])
    blocos = [
        busca.relatorio,
        '\nITENS ENVIADOS AO ORÇAMENTO:\n' + _formatar_itens(plano.itens),
    ]
    if res['gravado']:
        blocos.append(f'\nOrçamento gravado com sucesso: {res["numero"] or "(número não retornado)"}')
    elif res['pendencias']:
        blocos.append('\nOrçamento NÃO gravado por divergência na conferência:\n- ' + '\n- '.join(res['pendencias']))

    return ResultadoTransferencia(
        etapa='ORCAMENTO',
        sucesso=sucesso,
        numero_orcamento=res['numero'],
        relatorio='\n'.join(blocos),
        pendencias=res['pendencias'],
        itens=plano.itens,
    )