"""Ajustes de DPI e maximização da janela do INTERSIG (via ctypes nativo)."""
import ctypes
from ctypes import wintypes

SW_RESTORE = 9
user32 = ctypes.windll.user32


def ativar_dpi_aware() -> None:
    """Faz os prints e cliques usarem a mesma escala real de pixels."""
    try:
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # Per-Monitor v2
    except Exception:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            try:
                user32.SetProcessDPIAware()
            except Exception:
                pass


def encontrar_janela_intersig() -> int | None:
    """Procura o handle (HWND) da janela principal do INTERSIG Vendas."""
    encontradas = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        tamanho = user32.GetWindowTextLengthW(hwnd)
        if tamanho == 0:
            return True
        buf = ctypes.create_unicode_buffer(tamanho + 1)
        user32.GetWindowTextW(hwnd, buf, tamanho + 1)
        titulo = buf.value.upper()
        if 'INTERSIG' in titulo and 'VENDAS' in titulo:
            encontradas.append(hwnd)
        return True

    user32.EnumWindows(callback, 0)
    return encontradas[0] if encontradas else None


def preparar_janela_intersig() -> bool:
    """Ativa DPI Aware e traz o Vendas para frente preservando o tamanho."""
    ativar_dpi_aware()
    hwnd = encontrar_janela_intersig()
    if not hwnd:
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)
    return True
