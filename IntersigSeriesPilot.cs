using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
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
        public uint Thread;
        public uint ProcessId;
        public string Title;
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

    public static Session Capture(string code)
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

        var grids = new List<IntPtr>();
        EnumChildWindows(window, (child, state) =>
        {
            if (WindowClass(child) == "TAdvStringGrid") grids.Add(child);
            return true;
        }, IntPtr.Zero);
        if (grids.Count != 1)
            throw new InvalidOperationException("A grade de séries do Vendas não pôde ser identificada.");

        return new Session { Window = window, Grid = grids[0], Thread = thread, ProcessId = processId, Title = title };
    }

    private static IntPtr Focus(Session session)
    {
        uint processId;
        var thread = GetWindowThreadProcessId(session.Window, out processId);
        if (GetForegroundWindow() != session.Window || WindowTitle(session.Window) != session.Title ||
            thread != session.Thread || processId != session.ProcessId || !IsChild(session.Window, session.Grid))
            throw new InvalidOperationException("A janela do produto perdeu o foco ou foi substituída.");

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
        if (ReadText(session, first).Length != 0)
            throw new InvalidOperationException("Para criar linhas, comece com uma única célula Série vazia.");

        // Inserir linhas is a Delphi graphic control without its own HWND. These
        // offsets come from this Vendas build's form resource at 96 DPI.
        const string expectedLayout = "01648fa4b1a98b618522017836124b73b7b6b8417034804067baac2c0585c83a";
        using (var process = Process.GetProcessById((int)session.ProcessId))
        using (var stream = File.OpenRead(process.MainModule.FileName))
        using (var sha256 = SHA256.Create())
        {
            var hash = BitConverter.ToString(sha256.ComputeHash(stream)).Replace("-", "");
            if (!string.Equals(hash, expectedLayout, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("A versão do Vendas mudou. Use linhas já preparadas até conferir o botão Inserir linhas.");
        }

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
