"""Orquestra a identificação para revisão, sem gravações no INTERSIG."""
from dataclasses import dataclass
from collections import defaultdict
from decimal import Decimal

from fluxo_identificacao import identificar, Vinculos, PedidoCompra, ItensEntrada, ItemRecebido
from solicitacoes import quantidade, formatar, validar_sku


@dataclass(frozen=True)
class Busca:
    compras: tuple
    relatorio: str
    resumo: str
    candidatos: tuple = ()
    total_nfs_esperado: Decimal | None = None


@dataclass(frozen=True)
class Candidato:
    referencia: str
    faturamento: str
    sku: str
    recebido: Decimal | None
    pendencias: tuple[str, ...]


def apresentar(resultado, varredura, registros, detalhes_pendentes):
    linhas = ['IDENTIFICAÇÃO SC → MATRIZ']
    if varredura.marco is not None:
        linhas.append(f'Marco: NF {varredura.marco.faturamento or "a conferir"} | Código {varredura.marco.movimento.codigo}')
        if varredura.marco.observacao_marco:
            linhas.append('Observação F2 do marco: ' + varredura.marco.observacao_marco)
    else:
        linhas.append('Marco de cotação não confirmado.')
    for pendencia in varredura.pendencias:
        linhas.append(f'Pendência de varredura: {pendencia}')
    if varredura.saidas:
        linhas.append('Saídas 359 sem cotação mais recentes que o marco pesquisado:')
        linhas.extend(f'Código {r.movimento.codigo} | Faturamento {r.faturamento or "a conferir"}' for r in varredura.saidas)
    recebidos = defaultdict(Decimal)
    referencias = set()
    candidatos = []
    total_nfs = Decimal(0)
    tem_nf_confirmada = False
    nf_sem_total = False
    for entrada in resultado.entradas:
        registro = registros[entrada.codigo]
        linhas.append(f'\nNF {registro.faturamento} | Código {entrada.codigo} | {entrada.status} | Vendedor: {entrada.vendedor or "não confirmado"}')
        if entrada.pedidos:
            linhas.append('Pedidos em F8: ' + ', '.join(entrada.pedidos))
        for compra in entrada.observacoes:
            linhas.append(f'Pedido {compra.numero} | Observações: ' + ' / '.join(compra.observacoes))
        if entrada.status == 'CONFIRMADO':
            tem_nf_confirmada = True
            total_fat = getattr(registro, 'total_fatura', None)
            if total_fat is not None:
                total_nfs += Decimal(str(total_fat))
            else:
                nf_sem_total = True
        for item in entrada.itens:
            quantidade_lida = item.quantidade if item.quantidade is not None else 'ilegível'
            linhas.append(f'Referência {entrada.codigo}/{item.item} | SKU {item.sku} | Recebido {quantidade_lida}')
            chave = (entrada.codigo, item.item)
            if chave not in referencias:
                try:
                    sku = validar_sku(item.sku)
                except ValueError:
                    continue
                try:
                    recebido = quantidade(item.quantidade)
                except ValueError:
                    recebido = None
                if recebido is not None:
                    recebidos[sku] += recebido
                referencias.add(chave)
                candidatos.append(Candidato(f'{entrada.codigo}/{item.item}', registro.faturamento,
                    sku, recebido, tuple(entrada.pendencias) + tuple(detalhes_pendentes.get(entrada.codigo, ()))))
        for pendencia in (*entrada.pendencias, *detalhes_pendentes.get(entrada.codigo, ())):
            linhas.append('  Revisar: ' + pendencia)
    pendentes = sum(bool(e.pendencias or detalhes_pendentes.get(e.codigo)) for e in resultado.entradas)
    resumo = (f'{len(resultado.entradas)} entrada(s) verificadas | {pendentes} com pendências | '
              f'{len(resultado.compras)} item(ns) confirmados')
    if not resultado.completo or any(detalhes_pendentes.values()) or varredura.pendencias or varredura.marco is None:
        resumo += ' | Resultado parcial: revisão necessária.'
    if recebidos:
        linhas.append('\nQuantidades recebidas identificadas (inclui itens aguardando revisão):')
        linhas.extend(f'SKU {sku}: {formatar(qtd)}' for sku,qtd in sorted(recebidos.items()))
    total_nfs_esperado = total_nfs.quantize(Decimal('0.01')) if (tem_nf_confirmada and not nf_sem_total) else None
    if tem_nf_confirmada and nf_sem_total:
        resumo += ' | Resultado parcial: valor total da NF de compra não confirmado.'
        linhas.append('\nRevisar: Total Fatura da NF de compra não confirmado na grade do Gerenciador.')
    return Busca(resultado.compras, '\n'.join(linhas), resumo, tuple(candidatos), total_nfs_esperado)


def buscar(app, inicio, fim, *, progresso=lambda _: None, interrompido=lambda: False,
           vendedores_confirmados=()):
    """Vincula a varredura com os leitores; mantém itens duvidosos fora do saldo."""
    from varredura import Varredura
    import detalhes

    motor = Varredura(app, inicio, fim, vendedores_confirmados=vendedores_confirmados)
    varredura = motor.executar(progresso=progresso, coletar_detalhes=True)
    registros = {r.movimento.codigo: r for r in varredura.candidatos}
    triagem = tuple((r.movimento, r.vendedor, r.status if varredura.marco else 'REVISAR')
                    for r in varredura.candidatos)
    imagens_f8 = dict(getattr(varredura, 'detalhes_f8', ()) or ())
    imagens_f4 = dict(getattr(varredura, 'detalhes_f4', ()) or ())
    erros_detalhes = dict(getattr(varredura, 'erros_detalhes', ()) or ())
    f8, f4 = {}, {}
    pendencias = defaultdict(list)

    def parado():
        return interrompido() or app.parar

    def ler_detalhe(registro, aba, leitor, cache):
        if parado():
            raise ValueError('Consulta interrompida.')
        codigo = registro.movimento.codigo
        if (codigo, aba) in erros_detalhes:
            pendencias[codigo].append(f'{aba}: {erros_detalhes[(codigo, aba)]}')
            return None
        try:
            if codigo in cache:
                imagem = cache[codigo]
            else:
                imagem = motor.abrir_aba(registro, aba)
            l = leitor(imagem, registro.faturamento)
            pendencias[codigo].extend(f'{aba}: {p}' for p in l.pendencias)
            return l
        except ValueError as erro:
            pendencias[codigo].append(f'{aba}: {erro}')
            return None

    # Reaproveita F8/F4 capturados na passada única; só navega se não vierem no cache.
    for pos, r in enumerate(varredura.candidatos, 1):
        if parado():
            break
        if varredura.marco is None or r.status != 'CONSULTAR F8':
            continue
        progresso(f'Lendo pedidos e produtos de {pos}/{len(registros)}…')
        f8[r.movimento.codigo] = ler_detalhe(r, 'F8', detalhes.ler_f8, imagens_f8)
        f4[r.movimento.codigo] = ler_detalhe(r, 'F4', detalhes.ler_f4, imagens_f4)

    def vinculos(m):
        l = f8.get(m.codigo)
        if l is None:
            return None
        direto = registros[m.codigo].pedido_f2
        if direto and l.completo and not l.pedidos:
            return Vinculos(m.codigo, (direto,), True)
        if direto and not l.pedidos and l.total==1 and all(p in (
                'Nenhum pedido vinculado legível.',
                'Itens ou pedidos ausentes, duplicados ou ocultos por rolagem.') for p in l.pendencias):
            pendencias[m.codigo]=[p for p in pendencias[m.codigo] if not p.startswith('F8:')]
            return Vinculos(m.codigo, (direto,), True)
        if direto and l.pedidos and direto not in l.pedidos:
            pendencias[m.codigo].append('Pedido no F2 diverge dos vínculos em F8.')
            return Vinculos(m.codigo, l.pedidos, False)
        apenas_cobertura = all(p in ('Não foi possível comprovar o total ou o fim da grade.',
                                       'Itens ou pedidos ausentes, duplicados ou ocultos por rolagem.')
                                for p in l.pendencias)
        return Vinculos(m.codigo, l.pedidos, l.completo, bool(l.pedidos and apenas_cobertura))

    def itens(m):
        l = f4.get(m.codigo)
        return (
            ItensEntrada(
                m.codigo,
                tuple(ItemRecebido(i.item, i.sku, i.quantidade, i.valor_unitario, i.total) for i in l.itens),
                l.completo,
            )
            if l
            else None
        )

    compras_abertas = False

    def compra(m, numero):
        nonlocal compras_abertas
        if parado():
            raise ValueError('Consulta interrompida.')
        progresso('Conferindo pedido de compra vinculado…')
        fontes = [getattr(registros[m.codigo], 'fornecedor', None),
                  getattr(f4.get(m.codigo), 'fornecedor', None),
                  getattr(f8.get(m.codigo), 'fornecedor', None)]
        fornecedores = [s for s in fontes if s]
        # Duas abas com o faturamento confirmado podem corroborar o código
        # quando o OCR da célula estreita do F2 diverge.
        fornecedor = fontes[1] if detalhes.fornecedor_confere(fontes[1], fontes[2]) else None
        if not fornecedor and fornecedores and all(detalhes.fornecedor_confere(fornecedores[0], s) for s in fornecedores):
            fornecedor = fornecedores[0]
        try:
            if not compras_abertas:
                app.compras()
                compras_abertas = True
            _, recorte = app.pedido(numero)
        except ValueError as erro:
            pendencias[m.codigo].append(f'Compra: {erro}')
            try:
                titulo_atual = app.titulo()
            except Exception:
                titulo_atual = ''
            if 'Pedidos de Compra' not in titulo_atual:
                compras_abertas = False
            return None
        if recorte is None:
            pendencias[m.codigo].append('Compra: resultado único não confirmado.')
            return None
        l = detalhes.ler_compra(app.tela(), numero, fornecedor_esperado=fornecedor)
        pendencias[m.codigo].extend(f'Compra: {p}' for p in l.pendencias)
        filial = '07' if detalhes.filial_sc(l.filial) else ''
        confere = detalhes.fornecedor_confere(l.fornecedor, fornecedor)
        return PedidoCompra(l.pedido, filial, confere, l.observacoes, l.completo)

    resultado = identificar(triagem, vinculos, compra, itens, interrompido=parado)
    for entrada in resultado.entradas:
        if entrada.status in ('CORPORATIVO','SC'):
            pendencias[entrada.codigo]=[p for p in pendencias[entrada.codigo] if not p.startswith('F4:')]
    return apresentar(resultado, varredura, registros, pendencias)