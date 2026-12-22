"""Etapa 2 (Orçamento SC → Matriz): preenche, aciona busca de custo do INTERSIG, confere e grava."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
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
)


@dataclass(frozen=True)
class ItemOrcamento:
    sku: str
    quantidade: Decimal
    verificar_custo: bool = True
    referencias: tuple[str, ...] = ()
    solicitacoes: tuple[int, ...] = ()
    custo_esperado: Decimal | None = None


@dataclass(frozen=True)
class PlanoOrcamento:
    configuracao: ConfiguracaoRota
    itens: tuple[ItemOrcamento, ...]

    @property
    def total_itens(self) -> int:
        return len(self.itens)

    @property
    def total_unidades(self) -> Decimal:
        return sum((item.quantidade for item in self.itens), Decimal(0))


def montar_plano(consolidados, configuracao: ConfiguracaoRota = ROTA_SC_MATRIZ) -> PlanoOrcamento:
    """Monta o plano consolidado marcando conferência de custo apenas para itens de NF."""
    itens = []
    vistos = set()
    for linha in consolidados:
        if isinstance(linha, Consolidado):
            sku = validar_sku(linha.sku)
            qtd = quantidade(linha.total)
            refs = tuple(linha.referencias)
            sols = tuple(linha.solicitacoes)
            verificar_custo = bool(refs)
            custo_esp = linha.ultimo_custo_nf
        elif isinstance(linha, dict):
            sku = validar_sku(linha['sku'])
            qtd = quantidade(linha['quantidade'])
            refs = tuple(linha.get('referencias', ()))
            sols = tuple(linha.get('solicitacoes', ()))
            if 'verificar_custo' in linha:
                verificar_custo = bool(linha['verificar_custo'])
            elif 'referencias' in linha:
                verificar_custo = bool(refs)
            else:
                verificar_custo = True
            custo_esp = (
                quantidade(linha['custo_esperado'], casas=6)
                if linha.get('custo_esperado') is not None
                else None
            )
        else:
            raise ValueError('Formato de item consolidado inválido.')

        if sku in vistos:
            raise ValueError(f'SKU duplicado na lista de orçamento: {sku}')
        vistos.add(sku)
        itens.append(
            ItemOrcamento(
                sku=sku,
                quantidade=qtd,
                verificar_custo=verificar_custo,
                referencias=refs,
                solicitacoes=sols,
                custo_esperado=custo_esp,
            )
        )

    if not itens:
        raise ValueError('Nenhum item para gerar orçamento.')

    return PlanoOrcamento(
        configuracao=configuracao,
        itens=tuple(sorted(itens, key=lambda i: i.sku)),
    )


def conferir_cabecalho_orcamento(
    cliente_lido: str,
    midia_lida: str,
    configuracao: ConfiguracaoRota = ROTA_SC_MATRIZ,
) -> tuple[bool, tuple[str, ...]]:
    pendencias = []
    cod_cliente = re.search(r'\b(\d+)\b', cliente_lido or '')
    if not cod_cliente or cod_cliente[1].lstrip('0') != configuracao.cliente_codigo.lstrip('0'):
        pendencias.append(f'Cliente esperado {configuracao.cliente_codigo}, lido: {cliente_lido!r}.')
    cod_midia = re.search(r'\b(\d+)\b', midia_lida or '')
    if not cod_midia or cod_midia[1].lstrip('0') != configuracao.midia_codigo.lstrip('0'):
        pendencias.append(f'Mídia esperada {configuracao.midia_codigo}, lida: {midia_lida!r}.')
    return not pendencias, tuple(pendencias)


def conferir_itens_tela(
    plano: PlanoOrcamento,
    itens_lidos,
    *,
    tolerancia_custo: Decimal = Decimal('0.01'),
) -> tuple[bool, tuple[str, ...]]:
    """Confere SKU e quantidade de tudo; coerência de custo/subtotal apenas para itens de NF."""
    pendencias = []
    esperados = {item.sku: item for item in plano.itens}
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
        lidos[sku] = (qtd, linha.get('custo_unitario'), linha.get('subtotal'))

    for sku, item in esperados.items():
        if sku not in lidos:
            pendencias.append(f'SKU {sku} ausente na tela do orçamento.')
            continue
        qtd_lida, custo_lido, subtotal_lido = lidos[sku]
        if qtd_lida != item.quantidade:
            pendencias.append(
                f'SKU {sku} com quantidade divergente: esperado {formatar(item.quantidade)}, lido {formatar(qtd_lida)}.'
            )
        if item.verificar_custo:
            try:
                custo_val = quantidade(custo_lido, casas=6) if custo_lido is not None else None
            except ValueError:
                custo_val = None
            if custo_val is None or custo_val <= 0:
                pendencias.append(f'SKU {sku} (NF) sem último custo válido após busca no INTERSIG.')
                continue
            if item.custo_esperado is not None and abs(custo_val - item.custo_esperado) > tolerancia_custo:
                pendencias.append(
                    f'SKU {sku} (NF) com custo incoerente com a NF: esperado {formatar(item.custo_esperado)}, '
                    f'orçamento {formatar(custo_val)}.'
                )
            if subtotal_lido is not None:
                try:
                    sub_val = quantidade(subtotal_lido, casas=4)
                    sub_esp = (qtd_lida * custo_val).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    if abs(sub_val - sub_esp) > Decimal('0.01'):
                        pendencias.append(
                            f'SKU {sku} (NF) com subtotal incoerente: esperado {formatar(sub_esp)}, '
                            f'lido {formatar(sub_val)}.'
                        )
                except ValueError:
                    pendencias.append(f'SKU {sku} (NF) com subtotal ilegível: {subtotal_lido!r}.')

    for sku in lidos:
        if sku not in esperados:
            pendencias.append(f'SKU inesperado na tela do orçamento: {sku}.')

    return not pendencias, tuple(pendencias)


def gerar_orcamento(
    driver,
    plano: PlanoOrcamento,
    *,
    gravar: bool = True,
    tolerancia_custo: Decimal = Decimal('0.01'),
    progresso=lambda _: None,
    interrompido=lambda: False,
) -> dict:
    """Abre o orçamento, preenche, aciona o botão de último custo do INTERSIG, confere e grava."""
    def checar_parada():
        if interrompido():
            raise ValueError('Orçamento interrompido pelo operador.')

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
    progresso('Acionando Busca custo da última entrada no INTERSIG…')
    driver.buscar_custo_ultima_entrada()

    checar_parada()
    progresso('Verificando automaticamente se o orçamento ficou coerente com as NFs…')
    resumo = driver.ler_resumo_tela() or {}
    ok_cab, pend_cab = conferir_cabecalho_orcamento(
        resumo.get('cliente', ''), resumo.get('midia', ''), c
    )
    ok_itens, pend_itens = conferir_itens_tela(
        plano, resumo.get('itens'), tolerancia_custo=tolerancia_custo
    )
    pendencias = pend_cab + pend_itens
    conferido = ok_cab and ok_itens

    numero_orcamento = ''
    gravado = False
    if gravar and conferido:
        checar_parada()
        progresso('Tudo coerente. Gravando orçamento no INTERSIG…')
        numero_orcamento = str(driver.gravar_orcamento() or '').strip()
        gravado = True

    return {
        'numero': numero_orcamento,
        'vendedor_preservado': vendedor,
        'itens_enviados': plano.total_itens,
        'resumo_tela': resumo,
        'conferido': conferido,
        'pendencias': pendencias,
        'gravado': gravado,
    }