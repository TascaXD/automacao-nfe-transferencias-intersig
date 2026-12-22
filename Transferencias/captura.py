# Adaptado de ConferenciaIntersig. Apenas captura e OCR.
import ctypes as c
import sys
from collections import Counter
from ctypes import wintypes as t
u=c.windll.user32
cb=c.WINFUNCTYPE(t.BOOL,t.HWND,t.LPARAM)
def info(h):
 b=c.create_unicode_buffer(300);u.GetClassNameW(h,b,300);cls=b.value;b.value='';u.GetWindowTextW(h,b,300);return cls,b.value
def enum(h):
 a=[]
 @cb
 def f(w,l):a.append(w);return True
 if h:u.EnumChildWindows(h,f,0)
 else:u.EnumWindows(f,0)
 return a
def pid(h):
 p=t.DWORD();u.GetWindowThreadProcessId(h,c.byref(p));return p.value

from pathlib import Path
from PIL import Image, ImageGrab

class ConsultaIncompleta(ValueError):
    pass

def rect(h):
    r=t.RECT()
    u.GetWindowRect(h,c.byref(r))
    return r

def capture(h):
    r=rect(h)
    width,height=r.right-r.left,r.bottom-r.top
    g=c.windll.gdi32
    dc=u.GetDC(h)
    mem=g.CreateCompatibleDC(dc)
    bmp=g.CreateCompatibleBitmap(dc,width,height)
    old=g.SelectObject(mem,bmp)
    try:
        if not u.PrintWindow(h,mem,2):
            # RemoteApp pode recusar PrintWindow mesmo estando visível.
            # Só usar pixels da tela com a janela confirmada em primeiro plano.
            foco = u.GetForegroundWindow()
            if not foco or pid(foco) != pid(h) or u.IsIconic(h):
                raise ConsultaIncompleta('O Windows não conseguiu ler a janela do Intersig.')
            u.WindowFromPoint.argtypes = (t.POINT,)
            u.WindowFromPoint.restype = t.HWND
            u.GetAncestor.argtypes = (t.HWND, t.UINT)
            u.GetAncestor.restype = t.HWND
            margem = min(25, width // 4, height // 4)
            pontos = [(x, y) for x in (margem, width // 2, width - margem)
                      for y in (margem, height // 4, height // 2, height - margem)]
            for x, y in pontos:
                alvo = u.WindowFromPoint(t.POINT(r.left + x, r.top + y))
                if alvo != h and u.GetAncestor(alvo, 2) != h:
                    raise ConsultaIncompleta('A janela de consulta está encoberta.')
            imagem = ImageGrab.grab(bbox=(r.left, r.top, r.right, r.bottom)).convert('RGB')
            atual = rect(h)
            if u.GetForegroundWindow() != foco or (atual.left, atual.top, atual.right, atual.bottom) != (r.left, r.top, r.right, r.bottom):
                raise ConsultaIncompleta('A janela mudou durante a captura.')
            return imagem
        import struct
        g.SelectObject(mem,old)
        header=struct.pack('<IiiHHIIiiII',40,width,-height,1,32,0,width*height*4,0,0,0,0)
        pixels=c.create_string_buffer(width*height*4)
        if not g.GetDIBits(mem,bmp,0,height,pixels,header,0):
            raise ConsultaIncompleta('Não foi possível ler a grade.')
        return Image.frombytes('RGB',(width,height),pixels.raw,'raw','BGRX')
    finally:
        g.SelectObject(mem,old)
        g.DeleteObject(bmp)
        g.DeleteDC(mem)
        u.ReleaseDC(h,dc)

def words(image):
    import asyncio
    from io import BytesIO

    libraries = str(Path.home() / 'Documents/Codex/ConferenciaIntersig/bibliotecas')
    if libraries not in sys.path:
        sys.path.insert(0, libraries)
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    async def recognize(data):
        stream = InMemoryRandomAccessStream()
        writer = DataWriter(stream)
        writer.write_bytes(data)
        await writer.store_async()
        await writer.flush_async()
        writer.detach_stream()
        stream.seek(0)
        decoder = await BitmapDecoder.create_async(stream)
        bitmap = await decoder.get_software_bitmap_async()
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise ConsultaIncompleta('O Windows não tem um idioma de reconhecimento de texto disponível.')
        result = await engine.recognize_async(bitmap)
        return [dict(text=w.text,x=w.bounding_rect.x,y=w.bounding_rect.y,h=w.bounding_rect.height,
                     width=w.bounding_rect.width)
                for line in result.lines for w in line.words]

    with BytesIO() as buffer:
        image.resize((image.width * 2, image.height * 2), Image.Resampling.LANCZOS).save(buffer, 'PNG')
        return asyncio.run(recognize(buffer.getvalue()))

def positioned_lines(data):
    rows=[]
    for word in sorted(data,key=lambda v:v['y']+v['h']/2):
        y=(word['y']+word['h']/2)/2
        if not rows or y-rows[-1][0]>5:
            rows.append((y,[]))
        rows[-1][1].append(word)
    return [sorted(row, key=lambda word: word['x']) for _, row in rows]
