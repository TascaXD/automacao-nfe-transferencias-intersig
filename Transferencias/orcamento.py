"""Etapa 2 (Orçamento SC → Matriz): preenche, aciona busca de custo do INTERSIG, confere e grava."""
from dataclasses import dataclass
from datetime import datetime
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
    centro_custo: str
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
    centro_custo='39',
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
    total_nfs_esperado: Decimal | None = None
    data_hora_minima: datetime | None = None

    @property
    def total_itens(self) -> int:
        return len(self.itens)

    @property
    def total_unidades(self) -> Decimal:
        return sum((item.quantidade for item in self.itens), Decimal(0))


def _decimal_monetario(valor) -> Decimal | None:
    if valor is None:
        return None
    texto = str(valor).strip().replace('R$', '').strip()
    if not texto:
        return None
    if ',' in texto and '.' in texto:
        texto = texto.replace('.', '').replace(',', '.')
    elif ',' in texto:
        texto = texto.replace(',', '.')
    try:
        return Decimal(texto)
    except Exception:
        return None


def montar_plano(
    consolidados,
    configuracao: ConfiguracaoRota = ROTA_SC_MATRIZ,
    *,
    total_nfs_esperado: Decimal | str | None = None,
    data_hora_minima: datetime | None = None,
) -> PlanoOrcamento:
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

    total_nf = _decimal_monetario(total_nfs_esperado)
    return PlanoOrcamento(
        configuracao=configuracao,
        itens=tuple(sorted(itens, key=lambda i: i.sku)),
        total_nfs_esperado=total_nf,
        data_hora_minima=data_hora_minima,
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


def conferir_data_hora_orcamento(
    data_hora_lida: datetime | str | None,
    data_hora_minima: datetime | None,
) -> tuple[bool, tuple[str, ...]]:
    """Valida se a data/hora do orçamento não é anterior à entrada das NFs."""
    if data_hora_minima is None or data_hora_lida is None:
        return True, ()
    if isinstance(data_hora_lida, datetime):
        lida = data_hora_lida
    else:
        texto = str(data_hora_lida).strip()
        m = re.search(r'(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2}(?::\d{2})?)', texto)
        if not m:
            return False, (f'Data/hora do orçamento ilegível: {data_hora_lida!r}.',)
        fmt = '%d/%m/%Y %H:%M:%S' if len(m.group(2)) == 8 else '%d/%m/%Y %H:%M'
        lida = datetime.strptime(f'{m.group(1)} {m.group(2)}', fmt)
    if lida < data_hora_minima:
        return False, (
            f'Data/hora do orçamento ({lida.strftime("%d/%m/%Y %H:%M")}) é anterior '
            f'à entrada da NF ({data_hora_minima.strftime("%d/%m/%Y %H:%M")}).',
        )
    return True, ()


def conferir_itens_tela(
    plano: PlanoOrcamento,
    itens_lidos,
    *,
    tolerancia_custo: Decimal = Decimal('0.01'),
    exigir_custo_nf: bool = False,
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
            custo_val = _decimal_monetario(custo_lido)
            if custo_val is None or custo_val <= 0:
                pendencias.append(f'SKU {sku} (NF) sem último custo válido após busca no INTERSIG.')
                continue
            if subtotal_lido is not None:
                sub_val = _decimal_monetario(subtotal_lido)
                if sub_val is None:
                    pendencias.append(f'SKU {sku} (NF) com subtotal ilegível: {subtotal_lido!r}.')
                else:
                    sub_esp = (qtd_lida * custo_val).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    # O INTERSIG exibe o custo unitário com 2 casas decimais, mas calcula com mais casas.
                    tol_arred = max(
                        Decimal('0.01'),
                        (qtd_lida * Decimal('0.005')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
                    )
                    if abs(sub_val - sub_esp) > tol_arred:
                        pendencias.append(
                            f'SKU {sku} (NF) com subtotal incoerente: esperado {formatar(sub_esp)}, '
                            f'lido {formatar(sub_val)}.'
                        )

    for sku in lidos:
        if sku not in esperados:
            pendencias.append(f'SKU inesperado na tela do orçamento: {sku}.')

    return not pendencias, tuple(pendencias)


def conferir_total_nfs(
    plano: PlanoOrcamento,
    total_orcamento_lido,
    itens_lidos,
    *,
    tolerancia_total: Decimal = Decimal('0.05'),
    exigir_total_nf: bool = False,
) -> tuple[bool, tuple[str, ...]]:
    """Compara o total dos itens de NF com o total esperado das NFs do Gerenciador."""
    tem_nf = any(i.verificar_custo for i in plano.itens)
    if plano.total_nfs_esperado is None:
        if exigir_total_nf and tem_nf:
            return False, ('Total esperado da(s) NF(s) de compra não confirmado para liberar a gravação.',)
        return True, ()

    tem_manual = any(not i.verificar_custo for i in plano.itens)
    if not tem_manual and total_orcamento_lido is not None:
        lido = _decimal_monetario(total_orcamento_lido)
        if lido is None:
            return False, (f'Total do orçamento ilegível: {total_orcamento_lido!r}.',)
        if abs(lido - plano.total_nfs_esperado) > tolerancia_total:
            return False, (
                f'Total do orçamento ({formatar(lido)}) diverge da soma das NFs '
                f'({formatar(plano.total_nfs_esperado)}).',
            )
        return True, ()

    # Quando há SKUs manuais, soma apenas os subtotais dos itens vindos de NF.
    skus_nf = {i.sku for i in plano.itens if i.verificar_custo}
    soma_nf = Decimal(0)
    for linha in itens_lidos or ():
        try:
            sku = validar_sku(linha['sku'])
        except (KeyError, ValueError, TypeError):
            continue
        if sku not in skus_nf:
            continue
        sub = _decimal_monetario(linha.get('subtotal'))
        if sub is None:
            qtd = _decimal_monetario(linha.get('quantidade')) or Decimal(0)
            custo = _decimal_monetario(linha.get('custo_unitario')) or Decimal(0)
            sub = (qtd * custo).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        soma_nf += sub

    if abs(soma_nf - plano.total_nfs_esperado) > tolerancia_total:
        return False, (
            f'Soma dos itens de NF no orçamento ({formatar(soma_nf)}) diverge da soma das NFs '
            f'do Gerenciador ({formatar(plano.total_nfs_esperado)}).',
        )
    return True, ()


def gerar_orcamento(
    driver,
    plano: PlanoOrcamento,
    *,
    gravar: bool = True,
    tolerancia_custo: Decimal = Decimal('0.01'),
    tolerancia_total: Decimal = Decimal('0.05'),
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
    ok_data, pend_data = conferir_data_hora_orcamento(
        resumo.get('data_hora'), plano.data_hora_minima
    )
    ok_itens, pend_itens = conferir_itens_tela(
        plano, resumo.get('itens'), tolerancia_custo=tolerancia_custo, exigir_custo_nf=gravar
    )
    ok_total, pend_total = conferir_total_nfs(
        plano,
        resumo.get('total_orcamento'),
        resumo.get('itens'),
        tolerancia_total=tolerancia_total,
        exigir_total_nf=gravar,
    )
    pendencias = pend_cab + pend_data + pend_itens + pend_total
    conferido = ok_cab and ok_data and ok_itens and ok_total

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