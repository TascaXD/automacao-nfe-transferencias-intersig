using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

public static class IntersigSeriesPilot
{
    public sealed class Session
    {
        public IntPtr Window;
        public IntPtr Grid;
        public IntPtr OrderWindow;
        public uint Thread;
        public uint ProcessId;
        public string Title;
        public string OrderTitle;
    }

    public sealed class Cell
    {
        public IntPtr Handle;
        public Bounds Area;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct Bounds
    {
        public int Left, Top, Right, Bottom;

        public bool Contains(int x, int y)
        {
            return x >= Left && x < Right && y >= Top && y < Bottom;
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Point { public int X, Y; }

    [StructLayout(LayoutKind.Sequential)]
    private struct GuiThreadInfo
    {
        public int Size;
        public uint Flags;
        public IntPtr Active, Focus, Capture, MenuOwner, MoveSize, Caret;
        public Bounds CaretArea;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ScrollInfo
    {
        public uint Size, Mask;
        public int Minimum, Maximum;
        public uint Page;
        public int Position, TrackPosition;
    }

    private const string ExpectedLayout = "01648fa4b1a98b618522017836124b73b7b6b8417034804067baac2c0585c83a";
    private static readonly Regex OrderCaption = new Regex(
        @"^Separação do\(a\) contrato/devolução/pedido cód\.\s*([0-9]+)\s*$", RegexOptions.IgnoreCase);

    private delegate bool WindowCallback(IntPtr window, IntPtr state);

    [DllImport("user32.dll")]
    private static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll")]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);

    [DllImport("user32.dll")]
    private static extern bool GetGUIThreadInfo(uint thread, ref GuiThreadInfo info);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetWindowText(IntPtr window, StringBuilder text, int size);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern int GetClassName(IntPtr window, StringBuilder text, int size);

    [DllImport("user32.dll")]
    private static extern bool IsChild(IntPtr parent, IntPtr window);

    [DllImport("user32.dll")]
    private static extern IntPtr GetParent(IntPtr window);

    [DllImport("user32.dll")]
    private static extern bool EnumChildWindows(IntPtr parent, WindowCallback callback, IntPtr state);

    [DllImport("user32.dll")]
    private static extern bool EnumThreadWindows(uint thread, WindowCallback callback, IntPtr state);

    [DllImport("user32.dll")]
    private static extern bool IsWindowVisible(IntPtr window);

    [DllImport("user32.dll")]
    private static extern bool GetScrollInfo(IntPtr window, int bar, ref ScrollInfo info);

    [DllImport("user32.dll")]
    private static extern bool GetWindowRect(IntPtr window, out Bounds bounds);

    [DllImport("user32.dll")]
    private static extern bool ScreenToClient(IntPtr window, ref Point point);

    [DllImport("user32.dll")]
    private static extern IntPtr WindowFromPoint(Point point);

    [DllImport("user32.dll")]
    public static extern uint GetClipboardSequenceNumber();

    [DllImport("user32.dll", EntryPoint = "SendMessageTimeoutW", SetLastError = true)]
    private static extern IntPtr Send(
        IntPtr window, uint message, IntPtr wParam, IntPtr lParam,
        uint flags, uint timeout, out UIntPtr result);

    [DllImport("user32.dll", EntryPoint = "SendMessageTimeoutW", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr Send(
        IntPtr window, uint message, IntPtr wParam, StringBuilder lParam,
        uint flags, uint timeout, out UIntPtr result);

    [DllImport("user32.dll", EntryPoint = "SendMessageTimeoutW", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr Send(
        IntPtr window, uint message, IntPtr wParam, string lParam,
        uint flags, uint timeout, out UIntPtr result);

    private static string WindowClass(IntPtr window)
    {
        var text = new StringBuilder(128);
        GetClassName(window, text, text.Capacity);
        return text.ToString();
    }

    private static string WindowTitle(IntPtr window)
    {
        var text = new StringBuilder(256);
        GetWindowText(window, text, text.Capacity);
        return text.ToString();
    }

    public static Session Capture(string code, string orderNumber)
    {
        var window = GetForegroundWindow();
        var title = WindowTitle(window);
        var match = Regex.Match(title, @"^Séries do Produto cód\.\s*([0-9]+)\s*$");
        if (!match.Success || WindowClass(window) != "TForm_InsereLoteSerie")
            throw new InvalidOperationException("A janela de séries do Vendas não está em primeiro plano.");
        if (match.Groups[1].Value.TrimStart('0') != code.TrimStart('0'))
            throw new InvalidOperationException("O produto aberto no Vendas é diferente do produto no XML.");

        uint processId;
        var thread = GetWindowThreadProcessId(window, out processId);
        using (var process = Process.GetProcessById((int)processId))
        {
            if (!string.Equals(process.ProcessName, "VENDAS", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("A tela encontrada não pertence ao Vendas.");
        }

        var orders = new List<IntPtr>();
        EnumThreadWindows(thread, (candidate, state) =>
        {
            if (IsWindowVisible(candidate) && OrderCaption.IsMatch(WindowTitle(candidate)))
                orders.Add(candidate);
            return true;
        }, IntPtr.Zero);
        if (orders.Count != 1)
            throw new InvalidOperationException("Deixe apenas a tela de separação do pedido escolhido aberta no Vendas.");

        var orderTitle = WindowTitle(orders[0]);
        var order = OrderCaption.Match(orderTitle);
        if (!order.Success || order.Groups[1].Value.TrimStart('0') != orderNumber.TrimStart('0'))
            throw new InvalidOperationException("O número do pedido aberto no Vendas é diferente do número informado.");

        var grids = new List<IntPtr>();
        EnumChildWindows(window, (child, state) =>
        {
            if (WindowClass(child) == "TAdvStringGrid") grids.Add(child);
            return true;
        }, IntPtr.Zero);
        if (grids.Count != 1)
            throw new InvalidOperationException("A grade de séries do Vendas não pôde ser identificada.");

        return new Session
        {
            Window = window, Grid = grids[0], Thread = thread, ProcessId = processId, Title = title,
            OrderWindow = orders[0], OrderTitle = orderTitle
        };
    }

    private static IntPtr Focus(Session session)
    {
        uint processId;
        var thread = GetWindowThreadProcessId(session.Window, out processId);
        if (GetForegroundWindow() != session.Window || WindowTitle(session.Window) != session.Title ||
            thread != session.Thread || processId != session.ProcessId || !IsChild(session.Window, session.Grid))
            throw new InvalidOperationException("A janela do produto perdeu o foco ou foi substituída.");

        uint orderProcessId;
        if (GetWindowThreadProcessId(session.OrderWindow, out orderProcessId) != session.Thread ||
            orderProcessId != session.ProcessId || !IsWindowVisible(session.OrderWindow) ||
            WindowTitle(session.OrderWindow) != session.OrderTitle)
            throw new InvalidOperationException("A tela de separação do pedido foi alterada.");

        var info = new GuiThreadInfo { Size = Marshal.SizeOf(typeof(GuiThreadInfo)) };
        if (!GetGUIThreadInfo(thread, ref info) || info.Active != session.Window)
            throw new InvalidOperationException("Não foi possível verificar o foco do Vendas.");
        return info.Focus;
    }

    private static bool IsEditor(Session session, IntPtr focus)
    {
        return IsChild(session.Grid, focus) && WindowClass(focus) == "TAdvInplaceEdit";
    }

    public static bool HasEditorFocus(Session session)
    {
        return IsEditor(session, Focus(session));
    }

    public static void RequireFocus(Session session, IntPtr control)
    {
        if (Focus(session) != control)
            throw new InvalidOperationException("O foco do Vendas saiu do controle esperado.");
    }

    public static Cell RequireEditor(Session session)
    {
        var control = Focus(session);
        Bounds area;
        if (!IsEditor(session, control) || !GetWindowRect(control, out area) ||
            area.Right <= area.Left || area.Bottom <= area.Top)
            throw new InvalidOperationException("Selecione a célula Série e pressione F2 antes do fim da contagem.");
        return new Cell { Handle = control, Area = area };
    }

    public static void RequireNextCell(Cell previous, Cell next)
    {
        var step = next.Area.Top - previous.Area.Top;
        var height = previous.Area.Bottom - previous.Area.Top;
        if (previous.Area.Left != next.Area.Left || previous.Area.Right != next.Area.Right ||
            step < height || step > height + 12)
            throw new InvalidOperationException("A próxima linha visível da mesma coluna Série não foi confirmada.");
    }

    public static void RequireSamePosition(Cell previous, Cell current)
    {
        if (!IsSamePosition(previous, current))
            throw new InvalidOperationException("A posição da primeira célula mudou ao inserir as linhas.");
    }

    public static bool IsSamePosition(Cell previous, Cell current)
    {
        return previous.Area.Left == current.Area.Left && previous.Area.Top == current.Area.Top &&
            previous.Area.Right == current.Area.Right && previous.Area.Bottom == current.Area.Bottom;
    }

    private static void RequireCell(Session session, Cell cell)
    {
        var active = RequireEditor(session);
        if (active.Handle != cell.Handle ||
            !active.Area.Contains(cell.Area.Left, cell.Area.Top) ||
            !active.Area.Contains(cell.Area.Right - 1, cell.Area.Bottom - 1))
            throw new InvalidOperationException("A célula em edição mudou durante o preenchimento.");
    }

    public static string ReadText(Session session, Cell cell)
    {
        RequireCell(session, cell);
        return ReadControlText(cell.Handle);
    }

    private static string ReadControlText(IntPtr control)
    {
        var text = new StringBuilder(1024);
        UIntPtr result;
        CheckSend(Send(control, 0x000D, (IntPtr)text.Capacity, text, 3, 500, out result));
        return text.ToString();
    }

    public static void Insert(Session session, Cell cell, string value)
    {
        if (ReadText(session, cell).Length != 0)
            throw new InvalidOperationException("A célula Série já contém um valor.");

        UIntPtr result;
        CheckSend(Send(cell.Handle, 0x00C2, (IntPtr)1, value, 3, 500, out result));
    }

    public static void SelectCell(Session session, Cell cell)
    {
        Click(session, session.Grid, CenterOf(cell));
    }

    public static void SelectNextCell(Session session, Cell previous)
    {
        RequireFocus(session, session.Grid);
        var point = CenterOf(previous);
        point.Y += previous.Area.Bottom - previous.Area.Top + 2;
        Click(session, session.Grid, point);
    }

    public static void AddEmptyRows(Session session, Cell first, int count)
    {
        if (count < 1) return;
        // Inserir linhas is a Delphi graphic control without its own HWND. These
        // offsets come from this Vendas build's form resource at 96 DPI.
        RequireGrid(session, first, 1, count + 1);
        RequireEmpty(session, first);

        var spinners = new List<IntPtr>();
        EnumChildWindows(session.Window, (child, state) =>
        {
            if (WindowClass(child) == "TJvSpinEdit") spinners.Add(child);
            return true;
        }, IntPtr.Zero);
        if (spinners.Count != 1)
            throw new InvalidOperationException("O campo de quantidade do botão Inserir linhas não foi identificado.");

        var spinner = spinners[0];
        var panel = GetParent(spinner);
        Bounds area;
        if (WindowClass(panel) != "TPanel" || !IsChild(session.Window, panel) ||
            !GetWindowRect(spinner, out area) || area.Bottom <= area.Top)
            throw new InvalidOperationException("A posição do botão Inserir linhas não foi confirmada.");

        var offset = (int)Math.Round(56.0 * (area.Bottom - area.Top) / 22);
        var button = new Point { X = area.Left - offset, Y = (area.Top + area.Bottom) / 2 };
        for (var row = 0; row < count; row++)
        {
            Focus(session);
            if (ReadControlText(spinner).Trim() != "1")
                throw new InvalidOperationException("O campo ao lado de Inserir linhas precisa indicar 1.");
            Click(session, panel, button);
        }
    }

    public static void RequireKnownLayout(Session session)
    {
        using (var process = Process.GetProcessById((int)session.ProcessId))
        using (var stream = File.OpenRead(process.MainModule.FileName))
        using (var sha256 = SHA256.Create())
        {
            var hash = BitConverter.ToString(sha256.ComputeHash(stream)).Replace("-", "");
            if (!string.Equals(hash, ExpectedLayout, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("A versão do Vendas mudou. Confira o layout da grade antes de preencher.");
        }
    }

    public static void RequireEmpty(Session session, Cell cell)
    {
        if (ReadText(session, cell).Length != 0)
            throw new InvalidOperationException("A célula Série já contém um valor. Abra a grade com uma única linha vazia.");
    }

    public static void RequireGrid(Session session, Cell first, int expectedRows, int requiredCapacity)
    {
        RequireCell(session, first);
        Bounds grid;
        var scroll = new ScrollInfo { Size = (uint)Marshal.SizeOf(typeof(ScrollInfo)), Mask = 5 };
        if (!GetWindowRect(session.Grid, out grid) || grid.Right <= grid.Left || grid.Bottom <= grid.Top ||
            !GetScrollInfo(session.Grid, 1, ref scroll) || scroll.Position != scroll.Minimum)
            throw new InvalidOperationException("Não foi possível confirmar que a grade está no topo.");

        // The Delphi grid exposes no cells through UI Automation. Count the
        // rendered borders instead, including after the grid creates rows.
        using (var image = new Bitmap(grid.Right - grid.Left, grid.Bottom - grid.Top))
        {
            using (var graphics = Graphics.FromImage(image))
                graphics.CopyFromScreen(grid.Left, grid.Top, 0, 0, image.Size);
            var relative = new Bounds
            {
                Left = first.Area.Left - grid.Left, Right = first.Area.Right - grid.Left,
                Top = first.Area.Top - grid.Top, Bottom = first.Area.Bottom - grid.Top
            };
            int visibleCapacity = VerifyGridImage(image, relative, expectedRows);
            if (requiredCapacity > visibleCapacity)
                throw new InvalidOperationException("A grade não tem espaço para conferir todas as linhas dos seriais.");
        }
        RequireCell(session, first);
    }

    private static int VerifyGridImage(Bitmap image, Bounds editor, int expectedRows)
    {
        const int headerLine = unchecked((int)0xff787878);
        const int headerDivider = unchecked((int)0xff808080);
        const int rowLine = unchecked((int)0xffc0c0c0);
        const int background = unchecked((int)0xffffffe1);
        int header = -1;
        for (int y = 10; y < Math.Min(64, image.Height); y++)
        {
            int matches = 0;
            for (int x = 1; x < image.Width - 1; x++)
                if (image.GetPixel(x, y).ToArgb() == headerLine) matches++;
            if (matches >= image.Width * 3 / 4)
            {
                header = y;
                break;
            }
        }

        var dividers = new List<int>();
        if (header >= 0)
            for (int x = 1; x < image.Width - 1; x++)
                if (image.GetPixel(x, header - 3).ToArgb() == headerDivider &&
                    image.GetPixel(x, header - 4).ToArgb() == headerDivider)
                    dividers.Add(x);
        if (dividers.Count != 5 || dividers[1] - dividers[0] < 16)
            throw new InvalidOperationException("O layout das colunas do Vendas não pôde ser confirmado.");

        // Columns are gutter, Código, Série, Und and Quantidade.
        if (editor.Left < dividers[1] - 1 || editor.Right > dividers[2] + 2 ||
            editor.Top < header - 1 || editor.Top > header + 5)
            throw new InvalidOperationException("Pressione F2 na primeira linha da coluna Série.");

        int sample = dividers[0] + 3;
        int firstBottom = -1;
        int lastBorder = header;
        int rows = 0;
        bool blankTail = true;
        for (int y = header + 1; y < image.Height - 1; y++)
        {
            int color = image.GetPixel(sample, y).ToArgb();
            int neighbor = image.GetPixel(sample + 4, y).ToArgb();
            if (color == rowLine && neighbor == rowLine)
            {
                if (rows == 0) firstBottom = y;
                rows++;
                lastBorder = y;
                blankTail = true;
            }
            else if (color != background || neighbor != background)
                blankTail = false;
        }
        if (firstBottom < 0 || editor.Bottom > firstBottom + 2 || editor.Bottom <= header + 5 ||
            rows != expectedRows || !blankTail || image.Height - lastBorder <= firstBottom - header)
            throw new InvalidOperationException(
                expectedRows == 1 ? "Abra a grade no topo, com uma única linha visível." :
                    String.Format("A grade precisa mostrar exatamente {0} linhas desde o topo.", expectedRows));
        return (image.Height - header - 1) / (firstBottom - header) - 1;
    }

    private static Point CenterOf(Cell cell)
    {
        return new Point
        {
            X = (cell.Area.Left + cell.Area.Right) / 2,
            Y = (cell.Area.Top + cell.Area.Bottom) / 2
        };
    }

    private static void Click(Session session, IntPtr control, Point point)
    {
        Focus(session);
        if (WindowFromPoint(point) != control || !ScreenToClient(control, ref point))
            throw new InvalidOperationException("A posição do controle no Vendas mudou durante o preenchimento.");

        var coordinates = (IntPtr)((point.Y << 16) | (point.X & 0xffff));
        UIntPtr result;
        CheckSend(Send(control, 0x0201, (IntPtr)1, coordinates, 3, 500, out result));
        Focus(session);
        CheckSend(Send(control, 0x0202, IntPtr.Zero, coordinates, 3, 500, out result));
    }

    private static void CheckSend(IntPtr status)
    {
        if (status != IntPtr.Zero) return;
        var error = Marshal.GetLastWin32Error();
        if (error == 5)
            throw new InvalidOperationException("Abra o leitor como administrador quando o Vendas estiver como administrador.");
        throw new InvalidOperationException("O controle do Vendas não respondeu dentro do prazo.", new Win32Exception(error));
    }
}
