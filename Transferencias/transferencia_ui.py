"""Interface de Transferências SC → Matriz no padrão visual Syma."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from queue import Empty, SimpleQueue
import sqlite3
from threading import Event
import tkinter as tk
from tkinter import messagebox, ttk

from fluxo_transferencia import CHECKPOINT_PATH, executar_transferencia
from janela import ativar_dpi_aware, preparar_janela_intersig
from remoto import Remoto
from solicitacoes import Solicitacoes, formatar

# Paleta padrão Syma (mesma base de Conferência de Compras / Fotos por SKU).
BACKGROUND = '#f1f1f2'
CARD = '#ffffff'
INK = '#19191c'
MUTED = '#595961'
ACCENT = '#c60e2a'
ACCENT_HOVER = '#a20b23'
LINE = '#dedee2'
ZEBRA = '#f7f7f9'
SELECT_BG = '#fcebee'
BLACK = '#101011'
FONT = 'Segoe UI'
BOLD = 'Segoe UI Semibold'

ESTILOS_STATUS = {
    'neutro': (CARD, MUTED, LINE),
    'andamento': (CARD, INK, ACCENT),
    'sucesso': ('#e9f7ef', '#1b613c', '#b7e0c8'),
    'atencao': ('#fff8e9', '#824400', '#f1d69d'),
    'erro': ('#fcebee', '#872c38', '#f0bcc5'),
}

# Botão de retomar do checkpoint mantido no código para desenvolvimento futuro.
MOSTRAR_BOTAO_CONTINUAR = False


def _criar_logo(parent):
    label = tk.Label(parent, text='SYMA', bg=BLACK, fg='white', font=(BOLD, 16))
    caminho = Path(__file__).with_name('syma-logo.webp')
    try:
        from PIL import Image, ImageTk
        with Image.open(caminho) as logo:
            image = logo.convert('RGBA')
            start = round(image.width * 0.32)
            image.paste((255, 255, 255), (start, 0, image.width, image.height))
            image.putalpha(logo.convert('RGBA').getchannel('A'))
            foto = ImageTk.PhotoImage(image.resize((102, 34), Image.Resampling.LANCZOS))
            label.image = foto
            label.configure(image=foto)
    except (ImportError, OSError):
        pass
    return label


def _criar_icone_livro(cor='#ffffff', tamanho=20):
    """Desenha um ícone nítido de livro aberto usando Pillow (supersampling 4x)."""
    try:
        from PIL import Image, ImageDraw, ImageTk
        escala = 4
        s = tamanho * escala
        img = Image.new('RGBA', (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        w = max(2, int(1.6 * escala))
        # Páginas esquerda e direita abertas
        margem_x = int(s * 0.12)
        topo = int(s * 0.22)
        base = int(s * 0.78)
        meio = s // 2
        queda = int(s * 0.08)

        esq = [(margem_x, topo), (meio - int(s * 0.03), topo + queda),
               (meio - int(s * 0.03), base + queda // 2), (margem_x, base)]
        dir_ = [(s - margem_x, topo), (meio + int(s * 0.03), topo + queda),
                (meio + int(s * 0.03), base + queda // 2), (s - margem_x, base)]
        d.line(esq + [esq[0]], fill=cor, width=w, joint='curve')
        d.line(dir_ + [dir_[0]], fill=cor, width=w, joint='curve')
        # Linhas de texto discretas
        for frac in (0.38, 0.54):
            y_e = int(s * frac)
            d.line([(int(s * 0.22), y_e), (meio - int(s * 0.11), y_e + int(s * 0.03))],
                   fill=cor, width=max(1, int(1.1 * escala)))
            d.line([(meio + int(s * 0.11), y_e + int(s * 0.03)), (int(s * 0.78), y_e)],
                   fill=cor, width=max(1, int(1.1 * escala)))
        return ImageTk.PhotoImage(img.resize((tamanho, tamanho), Image.Resampling.LANCZOS))
    except (ImportError, OSError):
        return None


def _configurar_estilos(root):
    style = ttk.Style(root)
    style.theme_use('clam')

    style.configure('TFrame', background=BACKGROUND)
    style.configure('Card.TFrame', background=CARD)
    style.configure('TLabel', background=BACKGROUND, foreground=INK, font=(FONT, 10))
    style.configure('Card.TLabel', background=CARD, foreground=INK, font=(FONT, 10))
    style.configure('Muted.TLabel', background=CARD, foreground=MUTED, font=(FONT, 9))

    style.configure(
        'Primary.TButton',
        font=(BOLD, 10),
        padding=(18, 9),
        relief='flat',
        borderwidth=0,
        background=ACCENT,
        foreground='white',
    )
    style.map(
        'Primary.TButton',
        background=[('disabled', LINE), ('active', ACCENT_HOVER), ('pressed', ACCENT_HOVER)],
        foreground=[('disabled', MUTED)],
    )

    style.configure(
        'Secondary.TButton',
        font=(BOLD, 9),
        padding=(13, 8),
        relief='flat',
        borderwidth=0,
        background=BACKGROUND,
        foreground=INK,
    )
    style.map(
        'Secondary.TButton',
        background=[('disabled', '#e8e8ec'), ('active', LINE), ('pressed', '#d2d2d8')],
        foreground=[('disabled', '#9a9aa2')],
    )

    style.configure(
        'Danger.TButton',
        font=(BOLD, 9),
        padding=(13, 8),
        relief='flat',
        borderwidth=0,
        background='#fcebee',
        foreground='#872c38',
    )
    style.map(
        'Danger.TButton',
        background=[('disabled', '#efefef'), ('active', '#f6d5dc')],
        foreground=[('disabled', '#a0a0a8')],
    )

    style.configure(
        'Syma.TEntry',
        fieldbackground='#fafafa',
        foreground=INK,
        bordercolor=LINE,
        lightcolor=LINE,
        darkcolor=LINE,
        padding=(8, 6),
        relief='solid',
        borderwidth=1,
    )
    style.map(
        'Syma.TEntry',
        bordercolor=[('focus', ACCENT)],
        lightcolor=[('focus', ACCENT)],
        darkcolor=[('focus', ACCENT)],
        fieldbackground=[('focus', CARD)],
    )

    style.configure('Syma.TNotebook', background=BACKGROUND, borderwidth=0, tabmargins=(0, 0, 0, 0))
    style.configure(
        'Syma.TNotebook.Tab',
        background='#e6e6ea',
        foreground=MUTED,
        font=(BOLD, 10),
        padding=(18, 9),
        borderwidth=0,
    )
    style.map(
        'Syma.TNotebook.Tab',
        background=[('selected', CARD), ('active', '#ededf0')],
        foreground=[('selected', INK), ('active', INK)],
        expand=[('selected', (0, 2, 0, 0))],
    )

    style.configure(
        'Search.Horizontal.TProgressbar',
        background=ACCENT,
        troughcolor=LINE,
        borderwidth=0,
        thickness=8,
    )

    style.configure(
        'Syma.Treeview',
        background=CARD,
        fieldbackground=CARD,
        foreground=INK,
        borderwidth=0,
        relief='flat',
        rowheight=34,
        font=(FONT, 10),
    )
    style.map(
        'Syma.Treeview',
        background=[('selected', SELECT_BG)],
        foreground=[('selected', INK)],
    )
    style.configure(
        'Syma.Treeview.Heading',
        background='#f6f6f8',
        foreground=INK,
        font=(BOLD, 9),
        relief='flat',
        borderwidth=0,
        padding=(10, 8),
    )
    style.map(
        'Syma.Treeview.Heading',
        background=[('active', '#ececf0')],
    )

    style.configure(
        'Syma.Vertical.TScrollbar',
        background='#d4d4da',
        troughcolor=CARD,
        borderwidth=0,
        arrowsize=12,
        width=10,
    )


def _criar_card(parent, barra_esquerda=False):
    frame = tk.Frame(parent, bg=CARD, highlightbackground=LINE, highlightthickness=1)
    if barra_esquerda:
        tk.Frame(frame, bg=ACCENT, width=4).pack(side='left', fill='y')
    corpo = tk.Frame(frame, bg=CARD)
    corpo.pack(side='left', fill='both', expand=True)
    return frame, corpo


def abrir():
    ativar_dpi_aware()
    root = tk.Tk()
    root.title('Transferências SC → Matriz')
    root.geometry('780x580')
    root.minsize(680, 500)
    root.configure(bg=BACKGROUND)

    try:
        banco = Solicitacoes()
    except (OSError, sqlite3.Error, KeyError) as erro:
        messagebox.showerror('Transferências', f'Não foi possível abrir o banco local: {erro}', parent=root)
        root.destroy()
        return

    _configurar_estilos(root)

    pool = ThreadPoolExecutor(max_workers=1)
    remoto = None
    em_execucao = False
    interrupcao = Event()
    mensagens = SimpleQueue()
    ultimo_relatorio = ''
    janela_relatorio = None
    texto_relatorio_popup = None

    # --- Cabeçalho Syma ---
    header = tk.Frame(root, bg=BLACK, padx=26, pady=12)
    header.pack(fill='x')
    _criar_logo(header).pack(side='left')
    tk.Frame(header, width=1, height=22, bg='#555555').pack(side='left', padx=14)
    tk.Label(
        header,
        text='Transferências SC → Matriz',
        font=(BOLD, 12),
        bg=BLACK,
        fg='white',
    ).pack(side='left')

    icone_livro = _criar_icone_livro(cor='#ffffff', tamanho=19)
    btn_relatorio = tk.Button(
        header,
        command=lambda: abrir_relatorio(),
        bg='#1f1f23',
        activebackground='#303036',
        fg='white',
        activeforeground='white',
        relief='flat',
        bd=0,
        cursor='hand2',
        padx=10,
        pady=6,
        font=(BOLD, 9),
        compound='left',
    )
    if icone_livro is not None:
        btn_relatorio.image = icone_livro
        btn_relatorio.configure(image=icone_livro, text='  Relatório')
    else:
        btn_relatorio.configure(text='📖 Relatório')
    btn_relatorio.pack(side='right')

    tk.Frame(root, bg=ACCENT, height=3).pack(fill='x')

    # --- Área principal com abas ---
    main = tk.Frame(root, bg=BACKGROUND, padx=26, pady=16)
    main.pack(fill='both', expand=True)

    abas = ttk.Notebook(main, style='Syma.TNotebook')
    abas.pack(fill='both', expand=True)

    aba_run = tk.Frame(abas, bg=BACKGROUND, pady=14)
    aba_extras = tk.Frame(abas, bg=BACKGROUND, pady=14)
    abas.add(aba_run, text='  Transferência  ')
    abas.add(aba_extras, text='  Solicitações  ')

    # --- Relatório em janela separada (acessado pelo botão de livro) ---
    def atualizar_popup_relatorio():
        if texto_relatorio_popup is None:
            return
        try:
            if not texto_relatorio_popup.winfo_exists():
                return
        except tk.TclError:
            return
        conteudo = ultimo_relatorio.strip() or (
            'Nenhum relatório gerado ainda nesta sessão.\n\n'
            'Execute uma transferência para visualizar o resumo completo, '
            'as notas conferidas e os itens enviados ao orçamento.'
        )
        texto_relatorio_popup.configure(state='normal')
        texto_relatorio_popup.delete('1.0', 'end')
        texto_relatorio_popup.insert('1.0', conteudo)
        texto_relatorio_popup.configure(state='disabled')

    def escrever_log(texto):
        nonlocal ultimo_relatorio
        ultimo_relatorio = texto or ''
        atualizar_popup_relatorio()

    def abrir_relatorio():
        nonlocal janela_relatorio, texto_relatorio_popup
        if janela_relatorio is not None:
            try:
                if janela_relatorio.winfo_exists():
                    atualizar_popup_relatorio()
                    janela_relatorio.deiconify()
                    janela_relatorio.lift()
                    janela_relatorio.focus_set()
                    return
            except tk.TclError:
                pass

        popup = tk.Toplevel(root)
        popup.title('Relatório da Transferência')
        popup.geometry('760x500')
        popup.minsize(560, 360)
        popup.configure(bg=BACKGROUND)
        popup.transient(root)
        janela_relatorio = popup

        topo_p = tk.Frame(popup, bg=BLACK, padx=22, pady=11)
        topo_p.pack(fill='x')
        tk.Label(
            topo_p,
            text='Relatório da Transferência',
            bg=BLACK,
            fg='white',
            font=(BOLD, 11),
        ).pack(side='left')
        tk.Frame(popup, bg=ACCENT, height=2).pack(fill='x')

        corpo_p = tk.Frame(popup, bg=BACKGROUND, padx=22, pady=16)
        corpo_p.pack(fill='both', expand=True)

        barra_p = tk.Frame(corpo_p, bg=BACKGROUND)
        barra_p.pack(fill='x', pady=(0, 10))
        tk.Label(
            barra_p,
            text='Resumo da última execução',
            bg=BACKGROUND,
            fg=INK,
            font=(BOLD, 12),
        ).pack(side='left')

        def copiar():
            conteudo = ultimo_relatorio.strip()
            if not conteudo:
                return
            try:
                popup.clipboard_clear()
                popup.clipboard_append(conteudo)
                btn_copiar.configure(text='Copiado')
            except tk.TclError:
                messagebox.showerror(
                    'Área de transferência',
                    'O Windows não permitiu copiar o relatório.',
                    parent=popup,
                )

        ttk.Button(barra_p, text='Fechar', command=popup.destroy, style='Secondary.TButton').pack(
            side='right', padx=(8, 0)
        )
        btn_copiar = ttk.Button(barra_p, text='Copiar relatório', command=copiar, style='Secondary.TButton')
        btn_copiar.pack(side='right')

        card_p, area_p = _criar_card(corpo_p, barra_esquerda=True)
        card_p.pack(fill='both', expand=True)
        txt = tk.Text(
            area_p,
            wrap='word',
            relief='flat',
            highlightthickness=0,
            borderwidth=0,
            bg=CARD,
            fg=INK,
            font=('Consolas', 10),
            padx=14,
            pady=12,
            state='disabled',
        )
        scroll = ttk.Scrollbar(area_p, orient='vertical', command=txt.yview, style='Syma.Vertical.TScrollbar')
        txt.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right', fill='y', padx=(0, 2), pady=2)
        txt.pack(side='left', fill='both', expand=True)
        texto_relatorio_popup = txt

        popup.bind('<Escape>', lambda _e: popup.destroy())
        atualizar_popup_relatorio()

    # --- Aba 1: Criar transferência ---
    hoje = date.today()
    inicio = tk.StringVar(value=hoje.replace(day=1).strftime('%d/%m/%Y'))
    fim = tk.StringVar(value=hoje.strftime('%d/%m/%Y'))
    resumo_extras = tk.StringVar(value='0 solicitação(ões) manual(is)')
    estado = tk.StringVar(value='Com o Vendas remoto aberto na Filial SC, clique em Iniciar transferência.')

    card_acao, corpo_acao = _criar_card(aba_run, barra_esquerda=True)
    card_acao.pack(fill='x')

    linha_topo = tk.Frame(corpo_acao, bg=CARD)
    linha_topo.pack(fill='x', padx=20, pady=(18, 6))

    tk.Label(
        linha_topo,
        text='Período de conferência',
        font=(BOLD, 13),
        bg=CARD,
        fg=INK,
    ).pack(side='left')

    badge_extras = tk.Label(
        linha_topo,
        textvariable=resumo_extras,
        font=(BOLD, 9),
        bg=BACKGROUND,
        fg=MUTED,
        padx=10,
        pady=4,
    )
    badge_extras.pack(side='right')

    tk.Label(
        corpo_acao,
        text='Consulta as entradas confirmadas no INTERSIG e inclui as solicitações manuais no orçamento da Filial SC.',
        font=(FONT, 9),
        bg=CARD,
        fg=MUTED,
        anchor='w',
    ).pack(fill='x', padx=20, pady=(0, 14))

    linha_campos = tk.Frame(corpo_acao, bg=CARD)
    linha_campos.pack(fill='x', padx=20, pady=(0, 18))

    bloco_ini = tk.Frame(linha_campos, bg=CARD)
    bloco_ini.pack(side='left', padx=(0, 14))
    tk.Label(bloco_ini, text='Data inicial', font=(BOLD, 9), bg=CARD, fg=MUTED).pack(anchor='w', pady=(0, 4))
    ttk.Entry(bloco_ini, textvariable=inicio, width=13, style='Syma.TEntry', font=(FONT, 10)).pack(anchor='w')

    bloco_fim = tk.Frame(linha_campos, bg=CARD)
    bloco_fim.pack(side='left')
    tk.Label(bloco_fim, text='Data final', font=(BOLD, 9), bg=CARD, fg=MUTED).pack(anchor='w', pady=(0, 4))
    ttk.Entry(bloco_fim, textvariable=fim, width=13, style='Syma.TEntry', font=(FONT, 10)).pack(anchor='w')

    acoes = tk.Frame(linha_campos, bg=CARD)
    acoes.pack(side='right', anchor='s')

    # Barra de progresso (visível apenas durante execução)
    progresso_frame = tk.Frame(aba_run, bg=BACKGROUND)
    progresso = ttk.Progressbar(progresso_frame, mode='indeterminate', style='Search.Horizontal.TProgressbar')
    progresso.pack(fill='x')

    # Cartão de status (compacto e com cor semântica)
    status_box = tk.Frame(aba_run, bg=CARD, highlightbackground=LINE, highlightthickness=1)
    status_box.pack(fill='x', pady=(14, 0))
    status_barra = tk.Frame(status_box, bg=LINE, width=4)
    status_barra.pack(side='left', fill='y')
    status_interno = tk.Frame(status_box, bg=CARD)
    status_interno.pack(side='left', fill='both', expand=True, padx=16, pady=14)
    status_titulo = tk.Label(status_interno, text='Pronto para iniciar', font=(BOLD, 10), bg=CARD, fg=INK, anchor='w')
    status_titulo.pack(fill='x')
    status_texto = tk.Label(
        status_interno,
        textvariable=estado,
        font=(FONT, 10),
        bg=CARD,
        fg=MUTED,
        anchor='w',
        justify='left',
        wraplength=620,
    )
    status_texto.pack(fill='x', pady=(3, 0))
    status_interno.bind(
        '<Configure>',
        lambda event: status_texto.configure(wraplength=max(200, event.width - 8)),
    )

    def definir_status(tipo, titulo, mensagem):
        fundo, cor_fg, cor_borda = ESTILOS_STATUS.get(tipo, ESTILOS_STATUS['neutro'])
        status_box.configure(bg=fundo, highlightbackground=cor_borda)
        status_barra.configure(bg=cor_borda if tipo != 'andamento' else ACCENT)
        status_interno.configure(bg=fundo)
        status_titulo.configure(text=titulo, bg=fundo, fg=cor_fg if tipo != 'neutro' else INK)
        status_texto.configure(bg=fundo, fg=cor_fg)
        estado.set(mensagem)

    def mostrar_progresso(ativo):
        if ativo:
            progresso_frame.pack(fill='x', pady=(12, 0), before=status_box)
            progresso.start(12)
        else:
            progresso.stop()
            progresso_frame.pack_forget()

    def interromper():
        interrupcao.set()
        if remoto is not None:
            remoto.parar = True
        definir_status('atencao', 'Interrompendo…', 'Aguardando a parada segura da automação.')

    def iniciar(usar_checkpoint=False):
        nonlocal em_execucao, remoto
        if em_execucao:
            return
        em_execucao = True
        interrupcao.clear()
        while not mensagens.empty():
            mensagens.get_nowait()
        escrever_log('')
        btn_criar.configure(state='disabled')
        btn_continuar.configure(state='disabled')
        btn_parar.configure(state='normal')
        btn_parar.pack(side='left', padx=(8, 0))
        mostrar_progresso(True)
        definir_status(
            'andamento',
            'Retomando transferência…' if usar_checkpoint else 'Transferência em andamento…',
            'Retomando do ponto salvo…' if usar_checkpoint else 'Iniciando transferência…',
        )

        periodo = (inicio.get().strip(), fim.get().strip())

        # Retira o painel da frente antes de capturar a janela remota.
        root.iconify()

        def trabalho():
            nonlocal remoto
            mensagens.put('Ativando o Vendas remoto… clique na janela do Vendas se necessário.')
            if not preparar_janela_intersig():
                raise ValueError('Não foi possível ativar o Vendas remoto na Filial SC.')
            remoto = Remoto(permitir_modal=usar_checkpoint)
            return executar_transferencia(
                remoto,
                *periodo,
                banco=banco,
                progresso=mensagens.put,
                interrompido=interrupcao.is_set,
                gravar=True,
                usar_checkpoint=usar_checkpoint,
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
            mostrar_progresso(False)
            btn_criar.configure(state='normal')
            btn_continuar.configure(state='normal' if CHECKPOINT_PATH.exists() else 'disabled')
            btn_parar.configure(state='disabled')
            btn_parar.pack_forget()
            try:
                if interrupcao.is_set():
                    definir_status('atencao', 'Transferência interrompida', 'A execução foi interrompida pelo usuário.')
                    root.deiconify()
                    return
                res = futuro.result()
                escrever_log(res.relatorio)
                if res.sucesso:
                    atualizar_extras()
                    num = f' {res.numero_orcamento}' if res.numero_orcamento else ''
                    definir_status(
                        'sucesso',
                        'Transferência concluída',
                        f'Orçamento{num} gravado no INTERSIG. Clique em Relatório para ver os detalhes.',
                    )
                    root.deiconify()
                else:
                    detalhe = ' | '.join(res.pendencias) or 'verifique o relatório para detalhes.'
                    definir_status('atencao', 'Atenção', detalhe)
                    root.deiconify()
            except Exception as erro:
                definir_status('erro', 'Erro na transferência', str(erro))
                root.deiconify()

        root.after(120, acompanhar)

    btn_criar = ttk.Button(
        acoes,
        text='Iniciar transferência',
        command=lambda: iniciar(False),
        style='Primary.TButton',
    )
    btn_criar.pack(side='left')

    # Mantido no código (oculto por padrão) para desenvolvimento futuro.
    btn_continuar = ttk.Button(
        acoes,
        text='Continuar (salvo)',
        command=lambda: iniciar(True),
        state='normal' if CHECKPOINT_PATH.exists() else 'disabled',
        style='Secondary.TButton',
    )
    if MOSTRAR_BOTAO_CONTINUAR:
        btn_continuar.pack(side='left', padx=(8, 0))

    btn_parar = ttk.Button(
        acoes,
        text='Interromper',
        command=interromper,
        state='disabled',
        style='Danger.TButton',
    )

    # --- Aba 2: Solicitações (Manual) ---
    card_form, corpo_form = _criar_card(aba_extras, barra_esquerda=True)
    card_form.pack(fill='x')

    var_sku = tk.StringVar()
    var_qtd = tk.StringVar()

    cabecalho_form = tk.Frame(corpo_form, bg=CARD)
    cabecalho_form.pack(fill='x', padx=18, pady=(14, 8))
    tk.Label(
        cabecalho_form,
        text='Solicitações manuais',
        font=(BOLD, 12),
        bg=CARD,
        fg=INK,
    ).pack(side='left')
    tk.Label(
        cabecalho_form,
        text='Pressione Enter para adicionar rapidamente',
        font=(FONT, 9),
        bg=CARD,
        fg=MUTED,
    ).pack(side='right')

    grade_form = tk.Frame(corpo_form, bg=CARD)
    grade_form.pack(fill='x', padx=18, pady=(0, 14))

    col_sku = tk.Frame(grade_form, bg=CARD)
    col_sku.pack(side='left', padx=(0, 12))
    tk.Label(col_sku, text='SKU', font=(BOLD, 9), bg=CARD, fg=MUTED).pack(anchor='w', pady=(0, 3))
    entry_sku = ttk.Entry(col_sku, textvariable=var_sku, width=18, style='Syma.TEntry', font=(FONT, 10))
    entry_sku.pack(anchor='w')

    col_qtd = tk.Frame(grade_form, bg=CARD)
    col_qtd.pack(side='left', padx=(0, 16))
    tk.Label(col_qtd, text='Quantidade', font=(BOLD, 9), bg=CARD, fg=MUTED).pack(anchor='w', pady=(0, 3))
    entry_qtd = ttk.Entry(col_qtd, textvariable=var_qtd, width=12, style='Syma.TEntry', font=(FONT, 10))
    entry_qtd.pack(anchor='w')

    botoes_form = tk.Frame(grade_form, bg=CARD)
    botoes_form.pack(side='left', anchor='s')

    # Card da tabela de pendentes
    card_tab, corpo_tab = _criar_card(aba_extras, barra_esquerda=False)
    card_tab.pack(fill='both', expand=True, pady=(10, 0))

    topo_tab = tk.Frame(corpo_tab, bg=CARD)
    topo_tab.pack(fill='x', padx=14, pady=(10, 4))
    tk.Label(topo_tab, text='Pendentes para próxima transferência', font=(BOLD, 10), bg=CARD, fg=INK).pack(side='left')
    lbl_qtd_pendentes = tk.Label(topo_tab, text='0 itens', font=(BOLD, 9), bg=BACKGROUND, fg=MUTED, padx=8, pady=2)
    lbl_qtd_pendentes.pack(side='right')

    area_tab = tk.Frame(corpo_tab, bg=CARD)
    area_tab.pack(fill='both', expand=True)

    tabela = ttk.Treeview(
        area_tab,
        columns=('sku', 'qtd', 'data'),
        show='headings',
        selectmode='browse',
        style='Syma.Treeview',
        height=5,
    )
    tabela.heading('sku', text='SKU', anchor='w')
    tabela.heading('qtd', text='Quantidade', anchor='e')
    tabela.heading('data', text='Data', anchor='center')
    tabela.column('sku', width=220, anchor='w', stretch=True)
    tabela.column('qtd', width=150, anchor='e', stretch=True)
    tabela.column('data', width=180, anchor='center', stretch=True)
    tabela.tag_configure('par', background=CARD)
    tabela.tag_configure('impar', background=ZEBRA)

    barra = ttk.Scrollbar(area_tab, orient='vertical', command=tabela.yview, style='Syma.Vertical.TScrollbar')
    tabela.configure(yscrollcommand=barra.set)

    aviso_vazio = tk.Label(
        area_tab,
        text='Nenhuma solicitação pendente.\nAdicione um SKU e quantidade acima para incluir na próxima transferência.',
        font=(FONT, 9),
        bg=CARD,
        fg=MUTED,
        justify='center',
        pady=18,
    )

    # Card de lotes enviados (cada transferência gravada vira 1 linha expansível com checkbox)
    card_lotes, corpo_lotes = _criar_card(aba_extras, barra_esquerda=False)
    card_lotes.pack(fill='both', expand=True, pady=(10, 0))

    topo_lotes = tk.Frame(corpo_lotes, bg=CARD)
    topo_lotes.pack(fill='x', padx=14, pady=(10, 6))
    tk.Label(topo_lotes, text='Enviados (Lotes)', font=(BOLD, 10), bg=CARD, fg=INK).pack(side='left')

    btn_excluir_lotes = ttk.Button(
        topo_lotes,
        text='Excluir lote',
        style='Danger.TButton',
        state='disabled',
    )
    btn_excluir_lotes.pack(side='right', padx=(8, 0))
    btn_restaurar_lotes = ttk.Button(
        topo_lotes,
        text='Restaurar para pendentes',
        style='Secondary.TButton',
        state='disabled',
    )
    btn_restaurar_lotes.pack(side='right')

    area_lotes = tk.Frame(corpo_lotes, bg=CARD)
    area_lotes.pack(fill='both', expand=True)

    arvore_lotes = ttk.Treeview(
        area_lotes,
        columns=('qtd', 'info'),
        show='tree headings',
        selectmode='browse',
        style='Syma.Treeview',
        height=4,
    )
    arvore_lotes.heading('#0', text='Lote / SKU (clique para expandir)', anchor='w')
    arvore_lotes.heading('qtd', text='Qtd', anchor='e')
    arvore_lotes.heading('info', text='Data / Orçamento', anchor='center')
    arvore_lotes.column('#0', width=320, anchor='w', stretch=True)
    arvore_lotes.column('qtd', width=100, anchor='e', stretch=True)
    arvore_lotes.column('info', width=210, anchor='center', stretch=True)
    arvore_lotes.tag_configure('lote', background='#f6f6f8', font=(BOLD, 9), foreground=INK)
    arvore_lotes.tag_configure('lote_marcado', background=SELECT_BG, font=(BOLD, 9), foreground=INK)
    arvore_lotes.tag_configure('item_lote', background=CARD, font=(FONT, 9), foreground=MUTED)

    barra_lotes = ttk.Scrollbar(area_lotes, orient='vertical', command=arvore_lotes.yview, style='Syma.Vertical.TScrollbar')
    arvore_lotes.configure(yscrollcommand=barra_lotes.set)

    aviso_lotes_vazio = tk.Label(
        area_lotes,
        text='Nenhum lote enviado ainda.\nAo gravar uma transferência, os SKUs pendentes são agrupados aqui.',
        font=(FONT, 9),
        bg=CARD,
        fg=MUTED,
        justify='center',
        pady=16,
    )

    registros = {}
    lotes_mapa = {}
    lotes_marcados = set()
    editando = None

    def _texto_lote(lote):
        marca = '☑' if lote.id in lotes_marcados else '☐'
        return f'{marca}  Lote #{lote.id}'

    def _atualizar_botoes_lote():
        ativos = bool(lotes_marcados)
        if not ativos:
            sel = arvore_lotes.selection()
            if sel:
                iid = sel[0]
                if iid.startswith('lote:'):
                    ativos = True
                elif iid.startswith('item:'):
                    pai = arvore_lotes.parent(iid)
                    ativos = pai.startswith('lote:')
        estado_btn = 'normal' if ativos else 'disabled'
        btn_restaurar_lotes.configure(state=estado_btn)
        btn_excluir_lotes.configure(state=estado_btn)

    def _lotes_alvo():
        if lotes_marcados:
            return sorted(lotes_marcados)
        sel = arvore_lotes.selection()
        if not sel:
            return []
        iid = sel[0]
        if iid.startswith('item:'):
            iid = arvore_lotes.parent(iid)
        if iid.startswith('lote:'):
            return [int(iid.split(':', 1)[1])]
        return []

    def _alternar_check_lote(lote_id):
        iid = f'lote:{lote_id}'
        lote = lotes_mapa.get(lote_id)
        if lote is None or not arvore_lotes.exists(iid):
            return
        if lote_id in lotes_marcados:
            lotes_marcados.remove(lote_id)
            arvore_lotes.item(iid, text=_texto_lote(lote), tags=('lote',))
        else:
            lotes_marcados.add(lote_id)
            arvore_lotes.item(iid, text=_texto_lote(lote), tags=('lote_marcado',))
        _atualizar_botoes_lote()

    def _clique_arvore_lotes(event):
        iid = arvore_lotes.identify_row(event.y)
        if not iid or not iid.startswith('lote:'):
            return
        elem = arvore_lotes.identify_element(event.x, event.y)
        if elem == 'Treeitem.indicator':
            return
        lote_id = int(iid.split(':', 1)[1])
        # Clique na área da checkbox marca/desmarca; no restante do texto expande/recolhe ao duplo clique.
        bbox = arvore_lotes.bbox(iid, '#0')
        if bbox and (event.x - bbox[0]) <= 34:
            _alternar_check_lote(lote_id)

    def _duplo_clique_lote(event):
        iid = arvore_lotes.identify_row(event.y)
        if iid and iid.startswith('lote:'):
            arvore_lotes.item(iid, open=not bool(arvore_lotes.item(iid, 'open')))

    def _espaco_lote(_event):
        sel = arvore_lotes.selection()
        if sel and sel[0].startswith('lote:'):
            _alternar_check_lote(int(sel[0].split(':', 1)[1]))

    def atualizar_lotes():
        lotes = banco.listar_lotes() if hasattr(banco, 'listar_lotes') else []
        lotes_mapa.clear()
        ids_existentes = {l.id for l in lotes}
        lotes_marcados.intersection_update(ids_existentes)
        arvore_lotes.delete(*arvore_lotes.get_children())
        for lote in lotes:
            lotes_mapa[lote.id] = lote
            qtd_itens = len(lote.itens)
            info = lote.criado_em
            if lote.numero_orcamento:
                info += f'  •  Orç. {lote.numero_orcamento}'
            tag_lote = 'lote_marcado' if lote.id in lotes_marcados else 'lote'
            iid_lote = f'lote:{lote.id}'
            arvore_lotes.insert(
                '',
                'end',
                iid=iid_lote,
                text=_texto_lote(lote),
                values=(f'{qtd_itens} SKU' if qtd_itens == 1 else f'{qtd_itens} SKUs', info),
                tags=(tag_lote,),
                open=False,
            )
            for item in lote.itens:
                arvore_lotes.insert(
                    iid_lote,
                    'end',
                    iid=f'item:{item.id}',
                    text=f'    SKU {item.sku}',
                    values=(formatar(item.quantidade), item.data),
                    tags=('item_lote',),
                )
        if not lotes:
            barra_lotes.pack_forget()
            arvore_lotes.pack_forget()
            aviso_lotes_vazio.pack(fill='both', expand=True)
        else:
            aviso_lotes_vazio.pack_forget()
            barra_lotes.pack(side='right', fill='y')
            arvore_lotes.pack(side='left', fill='both', expand=True)
        _atualizar_botoes_lote()

    def restaurar_lotes_acao():
        alvos = _lotes_alvo()
        if not alvos:
            return
        try:
            for lote_id in alvos:
                banco.restaurar_lote(lote_id)
                lotes_marcados.discard(lote_id)
            atualizar_extras()
        except (sqlite3.Error, OSError, ValueError) as erro:
            messagebox.showerror('Lotes', str(erro), parent=root)

    def excluir_lotes_acao():
        alvos = _lotes_alvo()
        if not alvos:
            return
        texto = (
            f'Excluir definitivamente o Lote #{alvos[0]} e seus SKUs?'
            if len(alvos) == 1
            else f'Excluir definitivamente {len(alvos)} lotes selecionados e seus SKUs?'
        )
        if not messagebox.askyesno('Excluir lote', texto, parent=root):
            return
        try:
            for lote_id in alvos:
                banco.excluir_lote(lote_id)
                lotes_marcados.discard(lote_id)
            atualizar_extras()
        except (sqlite3.Error, OSError, ValueError) as erro:
            messagebox.showerror('Lotes', str(erro), parent=root)

    btn_restaurar_lotes.configure(command=restaurar_lotes_acao)
    btn_excluir_lotes.configure(command=excluir_lotes_acao)
    arvore_lotes.bind('<Button-1>', _clique_arvore_lotes)
    arvore_lotes.bind('<Double-1>', _duplo_clique_lote)
    arvore_lotes.bind('<space>', _espaco_lote)
    arvore_lotes.bind('<<TreeviewSelect>>', lambda _e: _atualizar_botoes_lote())

    def limpar_form():
        nonlocal editando
        editando = None
        var_sku.set('')
        var_qtd.set('')
        tabela.selection_remove(*tabela.selection())
        btn_salvar.configure(text='Adicionar')
        btn_excluir.configure(state='disabled')

    def atualizar_extras():
        pedidos = banco.list()
        registros.clear()
        tabela.delete(*tabela.get_children())
        for idx, p in enumerate(pedidos):
            registros[str(p.id)] = p
            tag = 'par' if idx % 2 == 0 else 'impar'
            tabela.insert('', 'end', iid=str(p.id), values=(p.sku, formatar(p.quantidade), p.data), tags=(tag,))

        total = len(pedidos)
        resumo_extras.set(
            '1 solicitação manual' if total == 1 else f'{total} solicitações manuais'
        )
        lbl_qtd_pendentes.configure(text='1 item' if total == 1 else f'{total} itens')
        if total == 0:
            barra.pack_forget()
            tabela.pack_forget()
            aviso_vazio.pack(fill='both', expand=True)
        else:
            aviso_vazio.pack_forget()
            barra.pack(side='right', fill='y')
            tabela.pack(side='left', fill='both', expand=True)
        limpar_form()
        atualizar_lotes()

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

    def salvar_extra(_=None):
        try:
            if editando is None:
                banco.add(var_sku.get(), var_qtd.get())
            else:
                banco.update(editando, var_sku.get(), var_qtd.get())
            atualizar_extras()
            entry_sku.focus_set()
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

    btn_salvar = ttk.Button(botoes_form, text='Adicionar', command=salvar_extra, style='Primary.TButton')
    btn_salvar.pack(side='left', padx=(0, 8))
    ttk.Button(botoes_form, text='Limpar', command=limpar_form, style='Secondary.TButton').pack(side='left', padx=(0, 8))
    btn_excluir = ttk.Button(botoes_form, text='Excluir', command=excluir_extra, state='disabled', style='Danger.TButton')
    btn_excluir.pack(side='left')

    entry_sku.bind('<Return>', lambda _e: entry_qtd.focus_set())
    entry_qtd.bind('<Return>', salvar_extra)
    tabela.bind('<<TreeviewSelect>>', selecionar)
    atualizar_extras()

    def fechar():
        if em_execucao:
            interromper()
            definir_status('atencao', 'Aguarde…', 'Aguarde a interrupção antes de fechar.')
            return
        pool.shutdown(wait=False)
        root.destroy()

    root.protocol('WM_DELETE_WINDOW', fechar)
    root.mainloop()


if __name__ == '__main__':
    abrir()
