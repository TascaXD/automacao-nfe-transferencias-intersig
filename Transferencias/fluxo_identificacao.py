"""Valida evidências de compras de SC destinadas à Matriz, sem escrita no ERP."""
from dataclasses import dataclass
import re

from solicitacoes import CompraConfirmada, quantidade, validar_sku
from triagem import normalizar


@dataclass(frozen=True)
class Vinculos:
    codigo: str
    pedidos: tuple[str, ...]
    completo: bool
    candidatos_consultaveis: bool = False


@dataclass(frozen=True)
class PedidoCompra:
    numero: str
    filial: str
    fornecedor_confere: bool
    observacoes: tuple[str, str]
    completo: bool


@dataclass(frozen=True)
class ItemRecebido:
    item: str
    sku: str
    quantidade: object


@dataclass(frozen=True)
class ItensEntrada:
    codigo: str
    itens: tuple[ItemRecebido, ...]
    completo: bool


@dataclass(frozen=True)
class SaldoItem:
    codigo: str
    item: str
    transferido: object
    completo: bool


@dataclass(frozen=True)
class EntradaResultado:
    codigo: str
    vendedor: str | None
    status: str
    pedidos: tuple[str, ...] = ()
    observacoes: tuple[PedidoCompra, ...] = ()
    itens: tuple[ItemRecebido, ...] = ()
    saldos: tuple[SaldoItem, ...] = ()
    compras: tuple[CompraConfirmada, ...] = ()
    pendencias: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResultadoFluxo:
    entradas: tuple[EntradaResultado, ...]
    compras: tuple[CompraConfirmada, ...]
    interrompido: bool

    @property
    def completo(self):
        return not self.interrompido and not any(e.pendencias for e in self.entradas)


def destino_matriz(observacoes):
    """Aceita somente uma instrução inequívoca; outros textos exigem revisão.

    As duas observações já devem ter sido confirmadas como completas na origem.
    A lista restrita evita deduzir destino de menções, negativas ou tarefas mistas.
    """
    if len(observacoes) != 2 or any(not isinstance(obs, str) for obs in observacoes):
        return False
    afirmacao = re.compile(
        r'(?:MATRIZ|(?:DESTINO\s*:\s*|PARA\s+(?:A\s+)?|'
        r'(?:ENVIAR|MANDAR|TRANSFERIR|SEGUIR)\s+(?:PARA\s+)?(?:A\s+)?)MATRIZ)[.!]?', re.I)
    textos = [normalizar(obs) for obs in observacoes if obs.strip()]
    return bool(textos) and all(afirmacao.fullmatch(texto) for texto in textos)


def identificar(triagem, ler_f8, ler_compra, ler_f4, reconciliar, *, interrompido=lambda: False):
    """Apura compras somente a partir de candidatos da triagem confirmada.

    Os callbacks precisam atestar a leitura completa, inclusive todas as linhas,
    os vínculos do fornecedor/filial e a reconciliação individual. Qualquer dado
    faltante vira pendência explícita; nenhum saldo prévio é assumido como zero.
    """
    linhas = tuple(triagem)
    codigos = [m.codigo for m, _, _ in linhas]
    if len(set(codigos)) != len(codigos):
        raise ValueError('Movimento repetido na triagem.')
    resultados = []
    for movimento, vendedor, status in linhas:
        if interrompido():
            break
        resultados.append(_entrada(movimento, vendedor, status, ler_f8, ler_compra,
                                  ler_f4, reconciliar, interrompido))
    parou = len(resultados) != len(linhas) or interrompido()
    return ResultadoFluxo(tuple(resultados),
                         tuple(c for r in resultados for c in r.compras), parou)


def _entrada(m, vendedor, status, ler_f8, ler_compra, ler_f4, reconciliar, interrompido):
    pedidos, observacoes, itens, saldos, compras, pendencias = [], [], [], [], [], []

    def resultado(status_final):
        return EntradaResultado(m.codigo, vendedor, status_final, tuple(pedidos), tuple(observacoes),
                                tuple(itens), tuple(saldos), tuple(compras), tuple(pendencias))

    def revisar(mensagem):
        pendencias.append(mensagem)
        return resultado('REVISAR')

    def verificar_interrupcao():
        if interrompido():
            raise ValueError('Consulta interrompida.')

    if (m.filial, m.tipo, m.cor, m.valido) != ('07', 'E', 'roxa', True):
        return revisar('Movimento não confirmado como entrada roxa de SC.')
    if status == 'OUTRO RESPONSÁVEL':
        return resultado(status)
    if status != 'CONSULTAR F8':
        return revisar('Vendedor não confirmado na triagem F7.')

    etapa = 'F8'
    try:
        verificar_interrupcao()
        vinculos = ler_f8(m)
        identidade_f8 = vinculos is not None and vinculos.codigo == m.codigo
        if identidade_f8:
            pedidos.extend(vinculos.pedidos)
        else:
            pendencias.append('Vínculo F8 não confirmado com a entrada.')
        codigos_validos = bool(pedidos and len(set(pedidos)) == len(pedidos)
                               and all(re.fullmatch(r'[0-9]+', p) for p in pedidos))
        f8_confirmado = identidade_f8 and vinculos.completo and codigos_validos
        if not f8_confirmado:
            pendencias.append('F8 sem lista completa e inequívoca de pedidos.')

        # Um código legível pode ser consultado para revisão mesmo quando a
        # cobertura integral da grade ainda não foi comprovada.
        consultar = f8_confirmado or (identidade_f8 and vinculos.candidatos_consultaveis and codigos_validos)
        for pedido in pedidos if consultar else ():
            etapa = f'Compra {pedido}'
            verificar_interrupcao()
            compra = ler_compra(m, pedido)
            if compra is None or compra.numero != pedido:
                pendencias.append(f'{etapa}: número do pedido não confirmado.')
                continue
            observacoes.append(compra)
            if (not compra.completo or compra.filial != '07' or compra.fornecedor_confere is not True):
                pendencias.append(f'{etapa}: filial, fornecedor ou leitura incompleta.')
            elif not destino_matriz(compra.observacoes):
                pendencias.append(f'{etapa}: destino Matriz não confirmado pelas duas observações.')

        # Mantém o F4 visível mesmo se o destino não estiver comprovado, mas
        # não calcula disponibilidade em caso de vínculo de compra ambíguo.
        etapa = 'F4'
        verificar_interrupcao()
        f4 = ler_f4(m)
        if f4 is None or f4.codigo != m.codigo:
            return revisar('Identidade da entrada não confirmada em F4.')
        itens.extend(f4.itens)
        if not f4.completo or not itens:
            return revisar('F4 sem lista completa de produtos recebidos.')
        ids = set()
        for item in itens:
            if not item.item.strip() or item.item in ids:
                return revisar('F4 contém item sem referência ou duplicado.')
            ids.add(item.item)
            validar_sku(item.sku)
            quantidade(item.quantidade)
        if pendencias:
            return resultado('REVISAR')
        for item in itens:
            etapa = f'Reconciliação do item {item.item}'
            verificar_interrupcao()
            saldo = reconciliar(m, item)
            if saldo is None or saldo.codigo != m.codigo or saldo.item != item.item:
                pendencias.append(f'{etapa}: vínculo de transferência anterior não demonstrado.')
                continue
            saldos.append(saldo)
            if not saldo.completo:
                pendencias.append(f'{etapa}: transferências anteriores não confirmadas.')
                continue
            try:
                recebido = quantidade(item.quantidade)
                transferido = quantidade(saldo.transferido, permitir_zero=True)
                if transferido > recebido:
                    raise ValueError('Transferência superior à quantidade recebida.')
                compras.append(CompraConfirmada(validar_sku(item.sku), recebido, transferido,
                                                f'{m.codigo}/{item.item}'))
            except ValueError as erro:
                pendencias.append(f'{etapa}: {erro}')
    except ValueError as erro:
        return revisar(f'{etapa}: {erro}')
    return resultado('REVISAR' if pendencias else 'CONFIRMADO')
