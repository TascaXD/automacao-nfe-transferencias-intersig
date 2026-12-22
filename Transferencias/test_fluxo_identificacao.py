import unittest
from datetime import date
from decimal import Decimal

from fluxo_identificacao import (ItensEntrada, ItemRecebido, PedidoCompra,
                                Vinculos, destino_compra, destino_matriz, identificar)
from solicitacoes import Solicitacao, consolidar
from triagem import Movimento


def movimento(codigo='101'):
    return Movimento(codigo, date(2026, 12, 20), '07', 'E', True, '357', cor='roxa')


class TesteIdentificacao(unittest.TestCase):
    def executar(self, **trocas):
        m = movimento()
        callbacks = dict(
            ler_f8=lambda m: Vinculos(m.codigo, ('20', '21'), True),
            ler_compra=lambda m, p: PedidoCompra(p, '07', True, ('Enviar para a Matriz.', ''), True),
            ler_f4=lambda m: ItensEntrada(m.codigo, (ItemRecebido('1', '0012', '5,5'),
                                                         ItemRecebido('2', '0012', 2)), True))
        callbacks.update(trocas)
        return identificar([(m, 'SUSANA', 'CONSULTAR F8')], **callbacks)

    def test_destino_inequivoco(self):
        for observacoes in [('Matriz', ''), ('', 'DESTINO: MATRIZ'), ('Enviar para a matriz', 'Matriz')]:
            self.assertTrue(destino_matriz(observacoes))
        for observacoes in [('Não enviar para matriz', ''), ('Matriz / Corporativo', ''),
                            ('Matriz', 'Deixar SC'), ('', ''), ('Confirmar Matriz?', ''),
                            ('Enviar para matriz exceto item 2', ''), ('Matriz', None)]:
            self.assertFalse(destino_matriz(observacoes))
        self.assertEqual(destino_compra(('Pedido cliente por SC mesmo','Outra indicação')), 'SC')
        self.assertEqual(destino_compra(('Vendido cliente por SC, precisa transp.', '')), 'SC')
        self.assertIsNone(destino_compra(('Vendido cliente por SC, enviar Matriz', '')))

    def test_multiplos_pedidos_e_itens_mesmo_sku(self):
        r = self.executar()
        self.assertTrue(r.completo)
        self.assertEqual(r.entradas[0].pedidos, ('20', '21'))
        self.assertEqual(len(r.entradas[0].observacoes), 2)
        self.assertEqual(len(r.compras), 2)
        manual = [Solicitacao(1, '0012', Decimal('3'), '', '2026-12-20')]
        linha = consolidar(r.compras, manual)[0]
        self.assertEqual(linha.sku, '0012')
        self.assertEqual(linha.total, Decimal('10.5'))
        self.assertEqual(linha.referencias, ('101/1', '101/2'))

    def test_compra_destino_misto_nao_consolida(self):
        r = self.executar(ler_compra=lambda m, p: PedidoCompra(p, '07', True,
                              ('Matriz' if p == '20' else 'Corporativo', ''), True))
        self.assertFalse(r.completo)
        self.assertFalse(r.compras)
        self.assertEqual(len(r.entradas[0].itens), 2)
        self.assertIn('destinos diferentes', r.entradas[0].pendencias[0])

    def test_vinculos_incompletos_bloqueiam(self):
        for vinculo in [Vinculos('999', ('20',), True), Vinculos('101', ('20',), False),
                        Vinculos('101', ('20','20'), True), Vinculos('101', (), True)]:
            r = self.executar(ler_f8=lambda m: vinculo,
                              ler_compra=lambda *_: self.fail('Não pesquisar vínculo duvidoso'))
            self.assertFalse(r.completo)
            self.assertFalse(r.compras)
            if vinculo.codigo == '101':
                self.assertEqual(len(r.entradas[0].itens), 2)

    def test_busca_diagnostica_sem_cobertura_preserva_pendencia(self):
        chamadas = []
        def compra(m, p):
            chamadas.append(p)
            return PedidoCompra(p, '07', True, ('Matriz', ''), True)
        r = self.executar(ler_f8=lambda m: Vinculos(m.codigo, ('20',), False, True), ler_compra=compra)
        self.assertEqual(chamadas, ['20'])
        self.assertFalse(r.compras)
        self.assertFalse(r.completo)
        self.assertEqual(len(r.entradas[0].itens), 2)

    def test_identidade_e_fornecedor(self):
        for compra in [PedidoCompra('999', '07', True, ('Matriz', ''), True),
                       PedidoCompra('20', '02', True, ('Matriz', ''), True),
                       PedidoCompra('20', '07', False, ('Matriz', ''), True)]:
            r = self.executar(ler_compra=lambda m,p: compra)
            self.assertFalse(r.completo)
            self.assertFalse(r.compras)

    def test_itens_incompletos_nao_consolidam(self):
        r = self.executar(ler_f4=lambda m: ItensEntrada(m.codigo,
                          (ItemRecebido('1', '0012', 1),), False))
        self.assertFalse(r.compras)
        self.assertFalse(r.completo)

    def test_vendedor_inconclusivo_ou_duplicado(self):
        m = movimento()
        chamadas = [lambda *_: self.fail('Nenhuma leitura autorizada')] * 3
        r = identificar([(m, 'LUCAS', 'REVISAR')], *chamadas)
        self.assertFalse(r.completo)
        r = identificar([(m, 'Outro', 'OUTRO RESPONSÁVEL')], *chamadas)
        self.assertTrue(r.completo)
        self.assertFalse(r.compras)
        with self.assertRaisesRegex(ValueError, 'repetido'):
            identificar([(m, 'LUCAS', 'REVISAR')]*2, *chamadas)

    def test_interrupcao_preserva_pendencia(self):
        chamadas = []
        def f8(m):
            chamadas.append('f8')
            return Vinculos(m.codigo, ('20',), True)
        r = self.executar(ler_f8=f8, interrompido=lambda: bool(chamadas),
                          ler_compra=lambda *_: self.fail('Consulta interrompida'))
        self.assertTrue(r.interrompido)
        self.assertFalse(r.completo)
        self.assertEqual(r.entradas[0].pedidos, ('20',))


if __name__ == '__main__':
    unittest.main()
