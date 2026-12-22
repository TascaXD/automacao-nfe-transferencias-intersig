"""Domínio e orquestração em modo conferência da Etapa 2 (Orçamento SC → Matriz)."""
from dataclasses import dataclass
from decimal import Decimal
import re

from solicitacoes import Consolidado, formatar, quantidade, validar_sku


@dataclass(frozen=True)
class ConfiguracaoRota:
    nome: str
    origem_filial: str
    origem_nome: str
    cliente_codigo: str
    cliente_nome: str
    midia_codigo: str
    midia_nome: str
    custo_modo: str
    preservar_vendedor: bool = True
    exigir_confirmacao_humana: bool = True


ROTA_SC_MATRIZ = ConfiguracaoRota(
    nome='SC → Matriz',
    origem_filial='07',
    origem_nome='FILIAL SC',
    cliente_codigo='9605',
    cliente_nome='MATRIZ',
    midia_codigo='42',
    midia_nome='Cliente Ativo',
    custo_modo='ULTIMA_ENTRADA',
    preservar_vendedor=True,
    exigir_confirmacao_humana=True,
)


@dataclass(frozen=True)
class ItemOrcamento:
    sku: str
    quantidade: Decimal
    referencias: tuple[str, ...] = ()
    solicitacoes: tuple[int, ...] = ()
    unidade: str = ''
    custo_unitario: Decimal | None = None

    @property
    def subtotal(self) -> Decimal | None:
        if self.custo_unitario is None:
            return None
        return self.quantidade * self.custo_unitario


@dataclass(frozen=True)
class PlanoOrcamento:
    configuracao: ConfiguracaoRota
    itens: tuple[ItemOrcamento, ...]
    vendedor_atual: str = ''
    permitir_gravacao: bool = False

    @property
    def total_itens(self) -> int:
        return len(self.itens)

    @property
    def total_unidades(self) -> Decimal:
        return sum((item.quantidade for item in self.itens), Decimal(0))

    @property
    def total_valor(self) -> Decimal | None:
        if not self.itens or any(i.subtotal is None for i in self.itens):
            return None
        return sum((i.subtotal for i in self.itens if i.subtotal is not None), Decimal(0))

    def resumo_conferencia(self) -> str:
        c = self.configuracao
        linhas = [
            f'PLANO DE ORÇAMENTO — {c.nome}',
            f'Origem: {c.origem_filial} ({c.origem_nome})',
            f'Cliente: {c.cliente_codigo} ({c.cliente_nome})',
            f'Mídia: {c.midia_codigo} ({c.midia_nome})',
            'Custo: Busca custo da última entrada',
            f'Vendedor: {"preservar atual" if c.preservar_vendedor else "definido pela rota"}'
            + (f' [{self.vendedor_atual}]' if self.vendedor_atual else ''),
            f'Gravação automática: {"HABILITADA" if self.permitir_gravacao else "BLOQUEADA (modo conferência)"}',
            '',
            'ITENS CONSOLIDADOS:',
        ]
        for item in self.itens:
            qtd = formatar(item.quantidade)
            custo = f' | Custo: {formatar(item.custo_unitario)}' if item.custo_unitario is not None else ''
            sub = f' | Subtotal: {formatar(item.subtotal)}' if item.subtotal is not None else ''
            linhas.append(f'- SKU {item.sku} | Qtd: {qtd}{custo}{sub}')
        linhas.append('')
        linhas.append(f'Total de SKUs: {self.total_itens} | Total de unidades: {formatar(self.total_unidades)}')
        if self.total_valor is not None:
            linhas.append(f'Total estimado: {formatar(self.total_valor)}')
        return '\n'.join(linhas)


def montar_plano(consolidados, configuracao: ConfiguracaoRota = ROTA_SC_MATRIZ,
                 *, vendedor_atual: str = '', permitir_gravacao: bool = False) -> PlanoOrcamento:
    """Valida a lista consolidada da Etapa 1 e gera o plano da Etapa 2."""
    if permitir_gravacao and configuracao.exigir_confirmacao_humana:
        raise ValueError('Gravação automática bloqueada: exige confirmação explícita do operador.')
    itens = []
    vistos = set()
    for linha in consolidados:
        if isinstance(linha, Consolidado):
            sku = validar_sku(linha.sku)
            qtd = quantidade(linha.total)
            refs = tuple(linha.referencias)
            sols = tuple(linha.solicitacoes)
        elif isinstance(linha, dict):
            sku = validar_sku(linha['sku'])
            qtd = quantidade(linha['quantidade'])
            refs = tuple(linha.get('referencias', ()))
            sols = tuple(linha.get('solicitacoes', ()))
        else:
            raise ValueError('Formato de item consolidado inválido.')
        if sku in vistos:
            raise ValueError(f'SKU duplicado na lista de orçamento: {sku}')
        vistos.add(sku)
        itens.append(ItemOrcamento(sku=sku, quantidade=qtd, referencias=refs, solicitacoes=sols))
    if not itens:
        raise ValueError('Nenhum item consolidado para gerar orçamento.')
    return PlanoOrcamento(
        configuracao=configuracao,
        itens=tuple(sorted(itens, key=lambda i: i.sku)),
        vendedor_atual=vendedor_atual.strip(),
        permitir_gravacao=permitir_gravacao,
    )


def conferir_cabecalho_orcamento(cliente_lido: str, midia_lida: str,
                                 configuracao: ConfiguracaoRota = ROTA_SC_MATRIZ) -> tuple[bool, tuple[str, ...]]:
    """Valida se a tela aberta no Vendas remoto bate com a rota antes de prosseguir."""
    pendencias = []
    cod_cliente = re.search(r'\b(\d+)\b', cliente_lido or '')
    if not cod_cliente or cod_cliente[1].lstrip('0') != configuracao.cliente_codigo.lstrip('0'):
        pendencias.append(f'Cliente esperado {configuracao.cliente_codigo}, lido: {cliente_lido!r}.')
    cod_midia = re.search(r'\b(\d+)\b', midia_lida or '')
    if not cod_midia or cod_midia[1].lstrip('0') != configuracao.midia_codigo.lstrip('0'):
        pendencias.append(f'Mídia esperada {configuracao.midia_codigo}, lida: {midia_lida!r}.')
    return not pendencias, tuple(pendencias)


def conferir_itens_tela(plano: PlanoOrcamento, itens_lidos) -> tuple[bool, tuple[str, ...]]:
    """Compara os itens relidos da tela com o plano e exige custo unitário positivo."""
    pendencias = []
    esperados = {item.sku: item.quantidade for item in plano.itens}
    lidos = {}
    for linha in itens_lidos or ():
        try:
            sku = validar_sku(linha['sku'])
            qtd = quantidade(linha['quantidade'])
        except (KeyError, ValueError, TypeError):
            pendencias.append(f'Linha ilegível na tela: {linha!r}.')
            continue
        if sku in lidos:
            pendencias.append(f'SKU {sku} duplicado na tela do orçamento.')
            continue
        lidos[sku] = qtd
        custo = linha.get('custo_unitario')
        try:
            if custo is None or quantidade(custo) <= 0:
                pendencias.append(f'SKU {sku} sem custo da última entrada confirmado.')
        except ValueError:
            pendencias.append(f'SKU {sku} com custo inválido: {custo!r}.')

    for sku, qtd_esperada in esperados.items():
        if sku not in lidos:
            pendencias.append(f'SKU {sku} ausente na tela do orçamento.')
        elif lidos[sku] != qtd_esperada:
            pendencias.append(
                f'SKU {sku} com quantidade divergente: esperado {formatar(qtd_esperada)}, lido {formatar(lidos[sku])}.'
            )
    for sku in lidos:
        if sku not in esperados:
            pendencias.append(f'SKU inesperado na tela do orçamento: {sku}.')

    return not pendencias, tuple(pendencias)


def preparar_orcamento(driver, plano: PlanoOrcamento, *,
                       progresso=lambda _: None,
                       interrompido=lambda: False) -> dict:
    """Executa a sequência da Etapa 2 via um adaptador (driver) do Vendas remoto."""
    def checar_parada():
        if interrompido():
            raise ValueError('Preparação do orçamento interrompida pelo operador.')

    c = plano.configuracao
    checar_parada()
    progresso('Abrindo Venda → Orçamentos/Pedidos de Venda…')
    driver.abrir_novo_orcamento(c.origem_filial)

    checar_parada()
    progresso(f'Selecionando cliente {c.cliente_codigo} ({c.cliente_nome})…')
    driver.selecionar_cliente(c.cliente_codigo)

    checar_parada()
    vendedor = driver.ler_vendedor_atual() if c.preservar_vendedor else ''
    if c.preservar_vendedor and not vendedor:
        raise ValueError('Não foi possível confirmar o vendedor atual da Filial SC.')

    for idx, item in enumerate(plano.itens, 1):
        checar_parada()
        progresso(f'Inserindo item {idx}/{plano.total_itens}: SKU {item.sku} ({formatar(item.quantidade)})…')
        driver.inserir_item(item.sku, item.quantidade)

    checar_parada()
    progresso(f'Conferindo mídia {c.midia_codigo} ({c.midia_nome})…')
    driver.garantir_midia(c.midia_codigo)

    checar_parada()
    progresso('Executando Busca custo da última entrada…')
    driver.buscar_custo_ultima_entrada()

    checar_parada()
    progresso('Lendo resumo na tela para conferência…')
    resumo = driver.ler_resumo_tela() or {}
    ok_cab, pend_cab = conferir_cabecalho_orcamento(
        resumo.get('cliente', ''), resumo.get('midia', ''), c
    )
    ok_itens, pend_itens = conferir_itens_tela(plano, resumo.get('itens'))
    pendencias = pend_cab + pend_itens

    return {
        'vendedor_preservado': vendedor,
        'itens_enviados': plano.total_itens,
        'resumo_tela': resumo,
        'conferido': ok_cab and ok_itens,
        'pendencias': pendencias,
        'gravado': False,
    }