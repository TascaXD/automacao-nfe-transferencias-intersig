"""Interface simplificada: 1 botão para criar transferência + aba de solicitações (SKU e qtd)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from queue import Empty, SimpleQueue
import sqlite3
from threading import Event
import tkinter as tk
from tkinter import messagebox, ttk

from fluxo_transferencia import executar_transferencia
from janela import ativar_dpi_aware, preparar_janela_intersig
from remoto import Remoto
from solicitacoes import Solicitacoes, formatar


def abrir():
    ativar_dpi_aware()
    root = tk.Tk()
    root.title('Transferências SC → Matriz')
    root.geometry('760x520')
    root.minsize(680, 440)

    try:
        banco = Solicitacoes()
    except (OSError, sqlite3.Error, KeyError) as erro:
        messagebox.showerror('Transferências', f'Não foi possível abrir o banco local: {erro}', parent=root)
        root.destroy()
        return

    pool = ThreadPoolExecutor(max_workers=1)
    remoto = None
    em_execucao = False
    interrupcao = Event()
    mensagens = SimpleQueue()

    abas = ttk.Notebook(root)
    abas.pack(fill='both', expand=True, padx=10, pady=10)

    aba_run = ttk.Frame(abas, padding=12)
    aba_extras = ttk.Frame(abas, padding=12)
    abas.add(aba_run, text='Criar transferência')
    abas.add(aba_extras, text='Solicitações (Manual)')

    # --- Aba 1: Criar transferência ---
    hoje = date.today()
    inicio = tk.StringVar(value=hoje.replace(day=1).strftime('%d/%m/%Y'))
    fim = tk.StringVar(value=hoje.strftime('%d/%m/%Y'))

    topo = ttk.Frame(aba_run)
    topo.pack(fill='x', pady=(0, 8))
    ttk.Label(topo, text='Início:').pack(side='left', padx=(0, 4))
    ttk.Entry(topo, textvariable=inicio, width=12).pack(side='left', padx=(0, 12))
    ttk.Label(topo, text='Fim:').pack(side='left', padx=(0, 4))
    ttk.Entry(topo, textvariable=fim, width=12).pack(side='left', padx=(0, 16))

    resumo_extras = tk.StringVar(value='0 solicitação(ões) manual(is)')
    ttk.Label(topo, textvariable=resumo_extras).pack(side='right')

    acoes = ttk.Frame(aba_run)
    acoes.pack(fill='x', pady=6)
    estado = tk.StringVar(value='Deixe o Vendas remoto aberto na Filial SC (Consulta [F2]) e clique em Criar transferência.')
    ttk.Label(aba_run, textvariable=estado, wraplength=700).pack(anchor='w', pady=(4, 8))

    log = tk.Text(aba_run, height=16, wrap='word', state='disabled')
    log.pack(fill='both', expand=True)

    def escrever_log(texto):
        log.configure(state='normal')
        log.delete('1.0', 'end')
        log.insert('1.0', texto)
        log.configure(state='disabled')

    def interromper():
        interrupcao.set()
        if remoto is not None:
            remoto.parar = True
        estado.set('Interrompendo…')

    def iniciar():
        nonlocal em_execucao, remoto
        if em_execucao:
            return
        em_execucao = True
        interrupcao.clear()
        while not mensagens.empty():
            mensagens.get_nowait()
        escrever_log('')
        btn_criar.configure(state='disabled')
        btn_parar.configure(state='normal')
        estado.set('Iniciando transferência…')

        periodo = (inicio.get().strip(), fim.get().strip())

        def trabalho():
            nonlocal remoto
            preparar_janela_intersig()
            remoto = Remoto()
            return executar_transferencia(
                remoto,
                *periodo,
                banco=banco,
                progresso=mensagens.put,
                interrompido=interrupcao.is_set,
                gravar=True,
            )

        futuro = pool.submit(trabalho)

        def acompanhar():
            nonlocal em_execucao
            try:
                while True:
                    estado.set(mensagens.get_nowait())
            except Empty:
                pass
            if not futuro.done():
                root.after(120, acompanhar)
                return
            em_execucao = False
            btn_criar.configure(state='normal')
            btn_parar.configure(state='disabled')
            try:
                if interrupcao.is_set():
                    estado.set('Transferência interrompida.')
                    return
                res = futuro.result()
                escrever_log(res.relatorio)
                if res.sucesso:
                    estado.set(f'Concluído! Orçamento gravado: {res.numero_orcamento or "OK"}')
                else:
                    estado.set('Atenção: ' + (' | '.join(res.pendencias) or 'verifique o relatório abaixo.'))
            except Exception as erro:
                estado.set(f'Erro: {erro}')

        root.after(120, acompanhar)

    btn_criar = ttk.Button(acoes, text='Criar transferência', command=iniciar)
    btn_criar.pack(side='left', padx=(0, 8))
    btn_parar = ttk.Button(acoes, text='Interromper', command=interromper, state='disabled')
    btn_parar.pack(side='left')

    # --- Aba 2: Solicitações (Manual) ---
    form = ttk.LabelFrame(aba_extras, text='Adicionar SKU e quantidade', padding=8)
    form.pack(fill='x')
    var_sku = tk.StringVar()
    var_qtd = tk.StringVar()

    for col, (rotulo, var, larg) in enumerate((
        ('SKU', var_sku, 20),
        ('Quantidade', var_qtd, 16),
    )):
        ttk.Label(form, text=rotulo).grid(row=0, column=col, sticky='w', padx=4)
        ttk.Entry(form, textvariable=var, width=larg).grid(row=1, column=col, sticky='w', padx=4, pady=4)

    quadro = ttk.Frame(aba_extras)
    quadro.pack(fill='both', expand=True, pady=(10, 0))
    tabela = ttk.Treeview(quadro, columns=('sku', 'qtd', 'data'), show='headings', selectmode='browse')
    for col, tit, larg in (('sku', 'SKU', 180), ('qtd', 'Quantidade', 150), ('data', 'Data', 150)):
        tabela.heading(col, text=tit)
        tabela.column(col, width=larg)
    barra = ttk.Scrollbar(quadro, orient='vertical', command=tabela.yview)
    tabela.configure(yscrollcommand=barra.set)
    barra.pack(side='right', fill='y')
    tabela.pack(side='left', fill='both', expand=True)

    registros = {}
    editando = None

    def limpar_form():
        nonlocal editando
        editando = None
        var_sku.set('')
        var_qtd.set('')
        tabela.selection_remove(*tabela.selection())
        btn_salvar.configure(text='OK / Adicionar')
        btn_excluir.configure(state='disabled')

    def atualizar_extras():
        pedidos = banco.list()
        registros.clear()
        tabela.delete(*tabela.get_children())
        for p in pedidos:
            registros[str(p.id)] = p
            tabela.insert('', 'end', iid=str(p.id), values=(p.sku, formatar(p.quantidade), p.data))
        resumo_extras.set(f'{len(pedidos)} solicitação(ões) manual(is)')
        limpar_form()

    def selecionar(_=None):
        nonlocal editando
        sel = tabela.selection()
        if not sel:
            return
        p = registros[sel[0]]
        editando = p.id
        var_sku.set(p.sku)
        var_qtd.set(formatar(p.quantidade))
        btn_salvar.configure(text='Salvar edição')
        btn_excluir.configure(state='normal')

    def salvar_extra():
        try:
            if editando is None:
                banco.add(var_sku.get(), var_qtd.get())
            else:
                banco.update(editando, var_sku.get(), var_qtd.get())
            atualizar_extras()
        except (sqlite3.Error, OSError, ValueError) as erro:
            messagebox.showerror('Solicitações', str(erro), parent=root)

    def excluir_extra():
        if editando is None:
            return
        try:
            banco.delete(editando)
            atualizar_extras()
        except (sqlite3.Error, OSError, ValueError) as erro:
            messagebox.showerror('Solicitações', str(erro), parent=root)

    botoes_form = ttk.Frame(form)
    botoes_form.grid(row=2, column=0, columnspan=2, sticky='w', pady=4)
    btn_salvar = ttk.Button(botoes_form, text='OK / Adicionar', command=salvar_extra)
    btn_salvar.pack(side='left', padx=4)
    ttk.Button(botoes_form, text='Limpar', command=limpar_form).pack(side='left', padx=4)
    btn_excluir = ttk.Button(botoes_form, text='Excluir', command=excluir_extra, state='disabled')
    btn_excluir.pack(side='left', padx=4)

    tabela.bind('<<TreeviewSelect>>', selecionar)
    atualizar_extras()

    def fechar():
        if em_execucao:
            interromper()
            estado.set('Aguarde a interrupção antes de fechar.')
            return
        pool.shutdown(wait=False)
        root.destroy()

    root.protocol('WM_DELETE_WINDOW', fechar)
    root.mainloop()


if __name__ == '__main__':
    abrir()