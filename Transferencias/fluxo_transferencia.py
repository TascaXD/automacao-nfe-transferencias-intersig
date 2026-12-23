"""Orquestrador ponta a ponta: Gerenciador de Faturamentos + SKUs extras → Orçamento gravado."""
from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
from types import SimpleNamespace

from busca_automatica import buscar as buscar_padrao
from orcamento import ItemOrcamento, gerar_orcamento, montar_plano
from solicitacoes import Solicitacoes, consolidar, formatar

# Save temporário de depuração para pular a Etapa 1 após já validada.
CHECKPOINT_PATH = Path(__file__).resolve().parent / '.checkpoint_transferencia.json'


def salvar_checkpoint(inicio: str, fim: str, busca_resumo: str, busca_relatorio: str, plano, ids_manuais=()) -> Path:
    dados = {
        'inicio': inicio,
        'fim': fim,
        'busca_resumo': busca_resumo,
        'busca_relatorio': busca_relatorio,
        'ids_manuais': [int(i) for i in ids_manuais],
        'total_nfs_esperado': str(plano.total_nfs_esperado) if plano.total_nfs_esperado is not None else None,
        'itens': [
            {
                'sku': item.sku,
                'quantidade': str(item.quantidade),
                'verificar_custo': bool(item.verificar_custo),
                'custo_esperado': str(item.custo_esperado) if item.custo_esperado is not None else None,
            }
            for item in plano.itens
        ],
    }
    CHECKPOINT_PATH.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')
    return CHECKPOINT_PATH


def carregar_checkpoint():
    if not CHECKPOINT_PATH.exists():
        return None
    dados = json.loads(CHECKPOINT_PATH.read_text(encoding='utf-8'))
    itens = tuple(
        ItemOrcamento(
            sku=str(i['sku']),
            quantidade=Decimal(str(i['quantidade'])),
            verificar_custo=bool(i.get('verificar_custo', False)),
            custo_esperado=Decimal(str(i['custo_esperado'])) if i.get('custo_esperado') is not None else None,
        )
        for i in dados.get('itens', ())
    )
    if not itens:
        return None
    return dados, itens


def limpar_checkpoint() -> None:
    try:
        CHECKPOINT_PATH.unlink(missing_ok=True)
    except OSError:
        pass


@dataclass(frozen=True)
class ResultadoTransferencia:
    etapa: str
    sucesso: bool
    numero_orcamento: str
    relatorio: str
    pendencias: tuple[str, ...] = ()
    itens: tuple[ItemOrcamento, ...] = ()
    lote_id: int | None = None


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
    usar_checkpoint: bool = False,
) -> ResultadoTransferencia:
    """Executa Etapa 1 + Consolidação manual + Etapa 2 (criação e gravação do orçamento)."""
    def checar_parada():
        if interrompido():
            raise ValueError('Transferência interrompida pelo operador.')

    checar_parada()
    plano = None
    busca = None
    repositorio = banco
    ids_manuais = ()
    if usar_checkpoint:
        salvo = carregar_checkpoint()
        if salvo is None:
            raise ValueError('Nenhum checkpoint salvo encontrado. Execute "Criar transferência" primeiro.')
        dados_salvos, itens_salvos = salvo
        ids_manuais = tuple(int(i) for i in dados_salvos.get('ids_manuais', ()))
        busca = SimpleNamespace(
            resumo=dados_salvos.get('busca_resumo', ''),
            relatorio=dados_salvos.get('busca_relatorio', ''),
            compras=(),
        )
        plano = montar_plano(
            [
                {
                    'sku': i.sku,
                    'quantidade': i.quantidade,
                    'verificar_custo': i.verificar_custo,
                    'custo_esperado': i.custo_esperado,
                }
                for i in itens_salvos
            ],
            total_nfs_esperado=dados_salvos.get('total_nfs_esperado'),
        )
        progresso(f'Retomando checkpoint salvo ({len(plano.itens)} item(ns)) direto na Etapa 2/2…')

    if plano is None:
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
        ids_manuais = tuple(m.id for m in manuais)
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

        plano = montar_plano(consolidados, total_nfs_esperado=getattr(busca, 'total_nfs_esperado', None))
        try:
            salvar_checkpoint(inicio, fim, busca.resumo, busca.relatorio, plano, ids_manuais=ids_manuais)
        except OSError:
            pass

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
    progresso('Etapa 2/2: Criando orçamento no INTERSIG…')
    res = gerar_orcamento(
        driver_orcamento,
        plano,
        gravar=gravar,
        progresso=progresso,
        interrompido=interrompido,
    )

    sucesso = bool(res['gravado'] if gravar else res['conferido'])
    lote_id = None
    if res['gravado'] and ids_manuais:
        repo_lote = Solicitacoes() if repositorio is None else repositorio
        if hasattr(repo_lote, 'arquivar_em_lote'):
            lote_id = repo_lote.arquivar_em_lote(
                ids_manuais,
                numero_orcamento=res['numero'],
                periodo=f'{inicio} a {fim}',
            )

    blocos = [
        busca.relatorio,
        '\nITENS ENVIADOS AO ORÇAMENTO:\n' + _formatar_itens(plano.itens),
    ]
    if res['gravado']:
        blocos.append(f'\nOrçamento gravado com sucesso: {res["numero"] or "(número não retornado)"}')
        if lote_id is not None:
            blocos.append(f'Solicitações manuais agrupadas no Lote #{lote_id} ({len(ids_manuais)} item(ns)).')
    elif res['conferido']:
        blocos.append('\nOrçamento conferido e aguardando gravação manual.')
    elif res['pendencias']:
        blocos.append('\nOrçamento NÃO gravado por divergência na conferência:\n- ' + '\n- '.join(res['pendencias']))

    return ResultadoTransferencia(
        etapa='ORCAMENTO',
        sucesso=sucesso,
        numero_orcamento=res['numero'],
        relatorio='\n'.join(blocos),
        pendencias=res['pendencias'],
        itens=plano.itens,
        lote_id=lote_id,
    )
