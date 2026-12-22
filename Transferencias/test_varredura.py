import unittest
from unittest.mock import Mock, patch
from PIL import Image
from varredura import codigo_f2, cor_linha, dia_grade, observacao_f2, linha_ativa, Varredura, RegistroGrade
from triagem import Movimento
from datetime import date


class TestVarredura(unittest.TestCase):
    def test_codigo_tipo_sem_usar_legenda(self):
        with patch('varredura.ler',return_value='Código: 123 Entrada/Saída: SAÍDA'):
            self.assertEqual(codigo_f2(None),('123','S'))
        with patch('varredura.ler',return_value='Código: 123 Entrada/Saída:'):
            with self.assertRaises(ValueError): codigo_f2(None)

    def test_cor_grade(self):
        a=Image.new('RGB',(1301,769),(255,255,255)); a.paste((123,124,163),(0,230,1200,251))
        self.assertEqual(cor_linha(a,240),'roxa')

    def test_data_sem_inventar_digitos(self):
        a=Image.new('RGB',(1301,769),'white')
        with patch('varredura.ler',return_value='21/12/2026'):
            self.assertEqual(dia_grade(a,240),date(2026,12,21))
        with patch('varredura.ler',return_value='21 12 2026'):
            self.assertEqual(dia_grade(a,240),date(2026,12,21))
        with patch('varredura.ler',return_value='2/12/2026'):
            with self.assertRaises(ValueError): dia_grade(a,240)
        with patch('varredura.ler',side_effect=['21/12/2026','20/12/2026']+['']*4):
            with self.assertRaisesRegex(ValueError,'Data da linha'): dia_grade(a,240)

    def test_selecao_repetida_bloqueia_varredura(self):
        scan=Varredura(Mock(),'01/12/2026','21/12/2026')
        scan.total=2
        scan.inicio_grade=Mock(return_value=None)
        scan.selecionar=Mock(return_value=(None,240,'123','E'))
        with patch('varredura.cor_linha',return_value='branca'):
            resultado=scan.executar()
        self.assertIsNone(resultado.marco)
        self.assertIn('repetida',resultado.pendencias[0])

    def test_observacao_incompleta_bloqueia_marco(self):
        a=Image.new('RGB',(970,65),'white')
        with patch('varredura.c.words',return_value=[{'text':'cotação','y':115,'h':15}]):
            with self.assertRaises(ValueError): observacao_f2(a)
        with patch('varredura.c.words',return_value=[{'text':'cotação','y':12,'h':18}]):
            self.assertEqual(observacao_f2(a),'COTACAO')

    def test_reutiliza_posicao_so_com_codigo_confirmado(self):
        app=Mock()
        scan=Varredura(app,'01/12/2026','21/12/2026')
        scan.total=80
        scan.posicao=(17,'123','E')
        scan.conferir=Mock()
        scan.inicio_grade=Mock()
        scan.detalhe=Mock(return_value=('999','imagem','grade'))
        registro=RegistroGrade(17,Movimento('123',date(2026,12,21),'07','E',True,cor='roxa'),'999')
        with patch('varredura.codigo_f2',return_value=('123','E')):
            self.assertEqual(scan.abrir_aba(registro,'F4'),'imagem')
        scan.inicio_grade.assert_not_called()
        scan.selecionar=Mock(return_value=('grade',534,'456','E'))
        with patch('varredura.codigo_f2',return_value=('456','E')):
            with self.assertRaisesRegex(ValueError,'Registro alterado'):
                scan.abrir_aba(registro,'F7')
        scan.inicio_grade.assert_called_once()

    def test_avanco_nao_envia_seta_se_perdeu_selecao(self):
        app=Mock()
        scan=Varredura(app,'01/12/2026','21/12/2026')
        scan.conferir=Mock()
        with patch('varredura.codigo_f2',return_value=('123','E')), patch('varredura.linha_ativa',return_value=240):
            with self.assertRaisesRegex(ValueError,'não permaneceu selecionada'):
                scan.selecionar(15,'grade')
        app.tecla.assert_not_called()

    def test_subida_confirma_cada_movimento_previamente_lido(self):
        app=Mock()
        scan=Varredura(app,'01/12/2026','21/12/2026')
        scan.conferir=Mock()
        scan.movimentos_vistos={20:('120','S'),19:('119','E'),18:('118','E')}
        with patch('varredura.codigo_f2',side_effect=[('120','S'),('119','E'),('118','E')]), \
             patch('varredura.linha_ativa',return_value=513):
            scan.mover_grade('grade',20,18)
        self.assertEqual(scan.posicao,(18,'118','E'))
        self.assertEqual([c.args[0] for c in app.tecla.call_args_list],[38,38])

    def test_contorno_localiza_linha_ativa(self):
        a=Image.new('RGB',(1301,769),'white')
        a.paste((0,0,0),(33,513+9,130,513+11))
        a.paste((0,0,0),(33,534+6,130,534+8))
        self.assertEqual(linha_ativa(a),534)
        a.paste((0,0,0),(33,240+6,130,240+8))
        self.assertIsNone(linha_ativa(a))


if __name__=='__main__': unittest.main()
