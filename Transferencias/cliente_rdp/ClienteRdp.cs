using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using FUNCDESC = System.Runtime.InteropServices.ComTypes.FUNCDESC;
using TYPEATTR = System.Runtime.InteropServices.ComTypes.TYPEATTR;
using INVOKEKIND = System.Runtime.InteropServices.ComTypes.INVOKEKIND;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

internal sealed class PerfilRdp
{
    private readonly Dictionary<string, string> valores = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);

    public PerfilRdp(string caminho)
    {
        // Uma conexao programatica deve respeitar as restricoes aplicadas ao cliente convencional.
        foreach (string raiz in new[] { "HKEY_LOCAL_MACHINE", "HKEY_CURRENT_USER" })
        {
            string chave = raiz + @"\SOFTWARE\Policies\Microsoft\Windows NT\Terminal Services";
            foreach (string regra in new[] { "AllowSignedFiles", "AllowUnsignedFiles" })
                if (Object.Equals(Registry.GetValue(chave, regra, null), 0))
                    throw new InvalidOperationException("A politica RDP local restringe conexoes manuais. Consulte a TI.");
        }
        foreach (string linha in File.ReadAllLines(caminho))
        {
            string[] campos = linha.Split(new[] { ':' }, 3);
            if (campos.Length == 3 && !valores.ContainsKey(campos[0])) valores.Add(campos[0], campos[2]);
        }
        if (Numero("remoteapplicationmode") != 1 || !Texto("remoteapplicationprogram").StartsWith("||", StringComparison.Ordinal)
            || Texto("alternate shell") != Texto("remoteapplicationprogram") || Texto("full address") != Texto("alternate full address")
            || String.IsNullOrWhiteSpace(Texto("gatewayhostname")) || String.IsNullOrWhiteSpace(Texto("loadbalanceinfo"))
            || String.IsNullOrWhiteSpace(Texto("signature")) || String.IsNullOrWhiteSpace(Texto("signscope")))
            throw new InvalidOperationException("Perfil RemoteApp inesperado. Use o arquivo VENDAS publicado pela empresa.");
        if (!Path.GetFileName(caminho).Equals("VENDAS.rdp", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Selecione somente o perfil VENDAS.rdp.");
    }

    public string Texto(string chave)
    {
        string valor;
        if (!valores.TryGetValue(chave, out valor)) throw new InvalidOperationException("Campo ausente no perfil: " + chave);
        return valor;
    }

    public uint Numero(string chave) { return UInt32.Parse(Texto(chave)); }
}

// Host do Microsoft Remote Desktop ActiveX 10. O controle fica local.
internal sealed class HostRdp : AxHost
{
    public HostRdp() : base("A0C63C30-F08D-4AB4-907C-34905D770C7D") { }
    public object Controle { get { return GetOcx(); } }
}

internal sealed class InterfaceRdp
{
    private readonly ITypeLib biblioteca;
    private readonly Guid entrada = new Guid("2f079c4c-87b2-4afd-97ab-20cdb43038ae");
    private readonly Guid redirecionamento = new Guid("FDD029F9-9574-4DEF-8529-64B521CCCAA4");

    [DllImport("oleaut32.dll", CharSet = CharSet.Unicode)]
    private static extern int LoadTypeLibEx(string nome, int modo, out ITypeLib tipo);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int EnviarTeclas(IntPtr controle, int quantidade, [In] short[] soltar, [In] int[] dados);

    [UnmanagedFunctionPointer(CallingConvention.StdCall)]
    private delegate int DefinirBool(IntPtr controle, short valor);

    [DllImport("user32.dll")]
    private static extern uint MapVirtualKey(uint codigo, uint modo);

    public InterfaceRdp()
    {
        Marshal.ThrowExceptionForHR(LoadTypeLibEx(Path.Combine(Environment.SystemDirectory, "mstscax.dll"), 2, out biblioteca));
    }

    private FUNCDESC Funcao(Guid id, string nome, INVOKEKIND invocar)
    {
        ITypeInfo info;
        biblioteca.GetTypeInfoOfGuid(ref id, out info);
        IntPtr atributo;
        info.GetTypeAttr(out atributo);
        try
        {
            TYPEATTR tipo = (TYPEATTR)Marshal.PtrToStructure(atributo, typeof(TYPEATTR));
            for (int i = 0; i < tipo.cFuncs; i++)
            {
                IntPtr ponteiro;
                info.GetFuncDesc(i, out ponteiro);
                try
                {
                    FUNCDESC funcao = (FUNCDESC)Marshal.PtrToStructure(ponteiro, typeof(FUNCDESC));
                    string n, doc, arquivo; int contexto;
                    info.GetDocumentation(funcao.memid, out n, out doc, out contexto, out arquivo);
                    if (n == nome && funcao.invkind == invocar) return funcao;
                }
                finally { info.ReleaseFuncDesc(ponteiro); }
            }
        }
        finally { info.ReleaseTypeAttr(atributo); }
        throw new InvalidOperationException("Funcao COM indisponivel: " + nome);
    }

    private static IntPtr Consultar(object controle, Guid id)
    {
        IntPtr origem = Marshal.GetIUnknownForObject(controle);
        try
        {
            IntPtr alvo;
            Marshal.ThrowExceptionForHR(Marshal.QueryInterface(origem, ref id, out alvo));
            return alvo;
        }
        finally { Marshal.Release(origem); }
    }

    private static IntPtr Endereco(IntPtr alvo, FUNCDESC funcao)
    {
        return Marshal.ReadIntPtr(Marshal.ReadIntPtr(alvo), funcao.oVft);
    }

    private void DefinirPropriedadeBool(object controle, Guid id, string nome, bool ativar)
    {
        FUNCDESC funcao = Funcao(id, nome, INVOKEKIND.INVOKE_PROPERTYPUT);
        IntPtr alvo = Consultar(controle, id);
        try
        {
            var metodo = (DefinirBool)Marshal.GetDelegateForFunctionPointer(Endereco(alvo, funcao), typeof(DefinirBool));
            Marshal.ThrowExceptionForHR(metodo(alvo, ativar ? (short)-1 : (short)0));
        }
        finally { Marshal.Release(alvo); }
    }

    public void UsarNomeRedirecionado(object controle, bool ativar)
    {
        DefinirPropriedadeBool(controle, redirecionamento, "UseRedirectionServerName", ativar);
    }

    public void ConfigurarCredenciais(object controle, bool promptNoCliente)
    {
        var credenciais = new Guid("f50fa8aa-1c7d-4f59-b15c-a90cacae1fcb");
        DefinirPropriedadeBool(controle, credenciais, "PromptForCredsOnClient", promptNoCliente);
        DefinirPropriedadeBool(controle, credenciais, "AllowCredentialSaving", false);
    }

    public void ConferirEntrada(object controle)
    {
        FUNCDESC funcao = Funcao(entrada, "SendKeys", INVOKEKIND.INVOKE_FUNC);
        if (funcao.cParams != 3 || funcao.oVft < IntPtr.Size * 3) throw new InvalidOperationException("Assinatura SendKeys inesperada.");
        Marshal.Release(Consultar(controle, entrada));
    }

    public void SetaBaixo(object controle)
    {
        FUNCDESC funcao = Funcao(entrada, "SendKeys", INVOKEKIND.INVOKE_FUNC);
        int down = 1 | ((int)MapVirtualKey(0x28, 0) << 16) | (1 << 24);
        IntPtr alvo = Consultar(controle, entrada);
        try
        {
            var metodo = (EnviarTeclas)Marshal.GetDelegateForFunctionPointer(Endereco(alvo, funcao), typeof(EnviarTeclas));
            Marshal.ThrowExceptionForHR(metodo(alvo, 2, new short[] { 0, -1 }, new int[] { down, down | unchecked((int)0xc0000000) }));
        }
        finally { Marshal.Release(alvo); }
    }

    public void Evento(object controle, string nome, Delegate callback)
    {
        for (int i = 0; i < biblioteca.GetTypeInfoCount(); i++)
        {
            string n, doc, arquivo; int contexto;
            biblioteca.GetDocumentation(i, out n, out doc, out contexto, out arquivo);
            if (n != "IMsTscAxEvents") continue;
            ITypeInfo info; IntPtr attr;
            biblioteca.GetTypeInfo(i, out info);
            info.GetTypeAttr(out attr);
            Guid id;
            try { id = ((TYPEATTR)Marshal.PtrToStructure(attr, typeof(TYPEATTR))).guid; }
            finally { info.ReleaseTypeAttr(attr); }
            FUNCDESC funcao = Funcao(id, nome, INVOKEKIND.INVOKE_FUNC);
            ComEventsHelper.Combine(controle, id, funcao.memid, callback);
            return;
        }
        throw new InvalidOperationException("Eventos RDP indisponiveis.");
    }
}

internal sealed class JanelaRdp : Form
{
    private readonly PerfilRdp perfil;
    private readonly InterfaceRdp api = new InterfaceRdp();
    private readonly HostRdp host = new HostRdp();
    private readonly Label status = new Label();
    private readonly Button conectar = new Button(), desconectar = new Button(), testar = new Button();
    private readonly System.Windows.Forms.Timer temporizador = new System.Windows.Forms.Timer();
    private bool iniciado, aguardando;
    private dynamic Rdp { get { return host.Controle; } }

    [DllImport("user32.dll")] private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr h, out uint processo);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(IntPtr h, StringBuilder texto, int tamanho);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr h, StringBuilder texto, int tamanho);
    private delegate bool Enumerar(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] private static extern bool EnumWindows(Enumerar callback, IntPtr l);

    public JanelaRdp(PerfilRdp perfil)
    {
        this.perfil = perfil;
        Text = "Cliente RDP de teste - Vendas";
        ClientSize = new Size(560, 290);
        StartPosition = FormStartPosition.CenterScreen;
        var painel = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 125, Padding = new Padding(12) };
        status.AutoSize = false; status.Width = 520; status.Height = 48;
        status.Text = "Pronto. Feche o RemoteApp convencional antes de conectar.";
        conectar.Text = "Conectar Vendas"; conectar.Width = 150;
        desconectar.Text = "Desconectar"; desconectar.Width = 115; desconectar.Enabled = false;
        testar.Text = "Testar seta em 8 s"; testar.Width = 155; testar.Enabled = false;
        painel.Controls.AddRange(new Control[] { status, conectar, desconectar, testar });
        host.Dock = DockStyle.Fill;
        Controls.Add(host); Controls.Add(painel);
        conectar.Click += delegate { Conectar(); };
        desconectar.Click += delegate { Desconectar(); };
        testar.Click += delegate { AgendarTeste(); };
        temporizador.Interval = 8000;
        temporizador.Tick += delegate { Testar(); };
        FormClosing += delegate { Desconectar(); };
    }

    public static bool ClienteConvencionalAberto()
    {
        Process[] processos = Process.GetProcessesByName("mstsc");
        try { return processos.Length != 0; }
        finally { foreach (Process processo in processos) processo.Dispose(); }
    }

    private void Mensagem(string texto)
    {
        status.Text = texto;
        Console.WriteLine(texto);
    }

    public void Configurar()
    {
        dynamic r = Rdp;
        r.Server = perfil.Texto("full address");
        r.ColorDepth = (int)perfil.Numero("session bpp");
        dynamic a = r.AdvancedSettings8;
        a.RDPPort = (int)perfil.Numero("server port");
        a.LoadBalanceInfo = perfil.Texto("loadbalanceinfo");
        a.EnableCredSspSupport = true;
        a.AuthenticationLevel = (uint)2; // Validacao e aviso de identidade, conforme cliente convencional.
        a.GrabFocusOnConnect = false;
        a.EnableAutoReconnect = false;
        // O piloto de consulta nao necessita de recursos locais redirecionados.
        a.RedirectDrives = false; a.RedirectPrinters = false; a.RedirectPorts = false;
        a.RedirectSmartCards = false; a.RedirectClipboard = false;
        dynamic t = r.TransportSettings2;
        t.GatewayHostname = perfil.Texto("gatewayhostname");
        t.GatewayProfileUsageMethod = perfil.Numero("gatewayprofileusagemethod");
        t.GatewayUsageMethod = perfil.Numero("gatewayusagemethod");
        t.GatewayCredsSource = perfil.Numero("gatewaycredentialssource");
        t.GatewayUserSelectedCredsSource = perfil.Numero("gatewaycredentialssource");
        t.GatewayCredSharing = perfil.Numero("promptcredentialonce");
        api.UsarNomeRedirecionado(host.Controle, perfil.Numero("use redirection server name") == 1);
        api.ConfigurarCredenciais(host.Controle, perfil.Numero("prompt for credentials on client") == 1);
        r.RemoteProgram2.RemoteProgramMode = true;
        api.ConferirEntrada(host.Controle);
        api.Evento(host.Controle, "OnConnected", new Action(AoConectar));
        api.Evento(host.Controle, "OnDisconnected", new Action<int>(AoDesconectar));
        if ((int)r.Connected != 0) throw new InvalidOperationException("O controle deveria estar desconectado.");
    }

    private void Conectar()
    {
        if (ClienteConvencionalAberto()) { Mensagem("Bloqueado: feche o cliente RDP convencional e tente novamente."); return; }
        if (iniciado || (int)Rdp.Connected != 0) return;
        try
        {
            iniciado = true; conectar.Enabled = false; desconectar.Enabled = true;
            Mensagem("Conectando pelo perfil Vendas. Use o login oficial do Windows.");
            Rdp.Connect();
        }
        catch (Exception e) { Mensagem("Conexao falhou (" + e.GetType().Name + ", " + e.HResult.ToString("X8") + ")."); iniciado = false; conectar.Enabled = true; }
    }

    private void AoConectar()
    {
        try
        {
            if (!iniciado) return;
            // Somente o programa publicado especificado no perfil.
            Rdp.RemoteProgram2.ServerStartProgram(perfil.Texto("remoteapplicationprogram"), "", "", false,
                perfil.Texto("remoteapplicationcmdline"), false);
            Mensagem("Sessao conectada. Abra a grade de consulta no Vendas SC para testar.");
            testar.Enabled = true;
        }
        catch (Exception e) { Mensagem("Falha ao iniciar Vendas (" + e.HResult.ToString("X8") + ")."); Desconectar(); }
    }

    private void AoDesconectar(int motivo)
    {
        iniciado = false; aguardando = false; temporizador.Stop(); testar.Enabled = false;
        conectar.Enabled = true; desconectar.Enabled = false;
        Mensagem("Desconectado. Codigo RDP: " + motivo);
        try
        {
            uint estendido = (uint)Rdp.ExtendedDisconnectReason;
            status.Text = "Desconectado: " + (string)Rdp.GetErrorDescription((uint)motivo, estendido);
            Console.WriteLine("Codigo RDP estendido: " + estendido);
        }
        catch (Exception) { /* O codigo principal permanece disponivel. */ }
    }

    private void Desconectar()
    {
        temporizador.Stop(); aguardando = false;
        try { if (iniciado && (int)Rdp.Connected != 0) Rdp.Disconnect(); }
        catch (Exception e) { Mensagem("Falha no encerramento (" + e.HResult.ToString("X8") + ")."); }
    }

    private bool GradeUnica()
    {
        int grades = 0, outras = 0;
        uint pid = (uint)Process.GetCurrentProcess().Id;
        EnumWindows(delegate(IntPtr h, IntPtr l) {
            uint dono; GetWindowThreadProcessId(h, out dono);
            if (dono != pid || !IsWindowVisible(h)) return true;
            var classe = new StringBuilder(100); GetClassName(h, classe, classe.Capacity);
            if (classe.ToString() != "RAIL_WINDOW") return true;
            var texto = new StringBuilder(300); GetWindowText(h, texto, texto.Capacity);
            string titulo = texto.ToString();
            if (titulo.StartsWith("INTERSIG Vendas", StringComparison.OrdinalIgnoreCase)
                && titulo.IndexOf("FILIAL SC", StringComparison.OrdinalIgnoreCase) >= 0
                && titulo.IndexOf("Gerenciador de faturamentos", StringComparison.OrdinalIgnoreCase) >= 0) grades++;
            else outras++;
            return true;
        }, IntPtr.Zero);
        return grades == 1 && outras == 0;
    }

    private void AgendarTeste()
    {
        if (!iniciado || aguardando || !GradeUnica()) { Mensagem("Deixe aberta apenas a grade de consulta do Vendas SC."); return; }
        aguardando = true; testar.Enabled = false;
        Mensagem("Em 8 segundos: clique em outro programa. A seta sera enviada somente com foco externo.");
        temporizador.Start();
    }

    private void Testar()
    {
        temporizador.Stop(); aguardando = false; testar.Enabled = iniciado;
        IntPtr frente = GetForegroundWindow(); uint dono; GetWindowThreadProcessId(frente, out dono);
        if ((int)Rdp.Connected != 1 || ClienteConvencionalAberto() || !GradeUnica() || frente == IntPtr.Zero || dono == (uint)Process.GetCurrentProcess().Id)
        { Mensagem("Teste cancelado: sessao, grade ou foco externo nao confirmado."); return; }
        try
        {
            api.SetaBaixo(host.Controle);
            Mensagem("SendKeys aceito. Foco externo imediatamente preservado: " + (GetForegroundWindow() == frente) + ". Confirme a linha na grade.");
        }
        catch (Exception e) { Mensagem("SendKeys falhou (" + e.HResult.ToString("X8") + ")."); }
    }
}

internal static class Programa
{
    [STAThread]
    private static int Main(string[] args)
    {
        bool offline = Array.IndexOf(args, "--offline") >= 0;
        try
        {
            using (var unica = new Mutex(false, "Local\\Syma.Transferencias.ClienteRdp"))
            {
                if (!unica.WaitOne(0)) { Console.WriteLine("O piloto ja esta aberto."); return 2; }
                try
                {
                    string caminho = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "VENDAS.rdp");
                    var perfil = new PerfilRdp(caminho);
                    Application.EnableVisualStyles();
                    using (var janela = new JanelaRdp(perfil))
                    {
                        janela.Show();
                        janela.Configurar();
                        Console.WriteLine("Perfil e controle configurados sem conexao. Cliente convencional aberto: " + JanelaRdp.ClienteConvencionalAberto());
                        if (offline) { janela.Close(); return 0; }
                        Application.Run(janela);
                    }
                }
                finally { unica.ReleaseMutex(); }
            }
            return 0;
        }
        catch (Exception e)
        {
            Console.WriteLine("Falha local: " + e.GetType().Name + " (" + e.HResult.ToString("X8") + ")");
            if (!offline) MessageBox.Show("Falha na configuracao local. Consulte o console.", "Cliente RDP", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        }
    }
}
