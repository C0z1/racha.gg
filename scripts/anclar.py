"""Panel de Racha pegado al cliente de LoL en champ select (como el de u.gg): una ventana Edge --app propia, sin marco,
al costado de la ventana del cliente (RCLIENT), que la sigue al moverla y se esconde si minimizas el cliente o cambias
a otro programa. Solo lee la posición del cliente (FindWindow, GetWindowRect): nada de inyectar ni leer su memoria.
- Perfil propio (datos/edge-panel): Edge abre otro proceso y la ventana se encuentra por PID, como en ventana.py.
- Coordenadas físicas: el hilo del panel es per-monitor DPI aware (no toca al resto de HTC).
- shortcut: sigue al cliente sondeando cada 100 ms; si al arrastrar se nota el retraso, pasar a SetWinEventHook
  (EVENT_OBJECT_LOCATIONCHANGE, fuera de proceso).
Todo es «si se puede»: fuera de Windows, sin Edge o sin cliente, no hay panel y la ventana normal de Racha sigue igual."""
import subprocess, threading, time

import ventana

ANCHO = 440  # px lógicos (a 96 dpi) del panel
PASO = 0.1  # s entre vistazos al cliente
WS_CAPTION, WS_THICKFRAME, WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x00C00000, 0x00040000, 0x80, 0x40000
SWP_NOACTIVATE, SWP_SHOWWINDOW, SWP_FRAMECHANGED, SWP_NOMOVE_SIZE = 0x10, 0x40, 0x20, 0x3


def lugar(cliente, area, ancho):
    """(x, y, ancho, alto) del panel: a la derecha del cliente si cabe en el monitor, si no a la izquierda, y si no cabe
    en ningún lado, encima del costado derecho del cliente (la lista de amigos). Mismo alto que el cliente."""
    x0, y0, x1, y1 = cliente; ax0, ay0, ax1, ay1 = area
    y, alto = max(y0, ay0), min(y1, ay1) - max(y0, ay0)
    if x1 + ancho <= ax1: return (x1, y, ancho, alto)
    if x0 - ancho >= ax0: return (x0 - ancho, y, ancho, alto)
    return (min(x1, ax1) - ancho, y, ancho, alto)


def visible(cliente_ok, minimizado, pid_frente, pid_cliente, pid_panel):
    """El panel se ve solo con el cliente a la vista y al frente él o el panel (no tapa otro programa)."""
    return cliente_ok and not minimizado and pid_frente in (pid_cliente, pid_panel)


class Panel:
    def __init__(self):
        self.proc = self.hilo = None; self.on = False; self.lock = threading.Lock()

    def vivo(self): return self.on and self.proc is not None and self.proc.poll() is None

    def abrir(self, url, perfil):
        """Abre el panel (si no está) y lo deja siguiendo al cliente. False sin Windows o sin Edge."""
        with self.lock:
            if self.vivo(): return True
            if not ventana._win() or not (e := ventana.edge()): return False
            self.proc = subprocess.Popen([e, f"--app={url}", f"--user-data-dir={perfil}", "--force-dark-mode", "--disable-features=Translate,msEdgeTranslate",
                                          "--lang=es", f"--window-size={ANCHO},800", "--window-position=-32000,-32000", "--no-first-run", "--no-default-browser-check"])
            ventana._al_job(self.proc.pid)  # si Racha muere, el panel también
            self.on = True; self.hilo = threading.Thread(target=self._seguir, args=(self.proc,), daemon=True); self.hilo.start()
            return True

    def cerrar(self):
        with self.lock:
            self.on = False
            if self.proc and self.proc.poll() is None:
                try: self.proc.terminate()
                except OSError: pass
            self.proc = None

    def _seguir(self, proc):
        ctypes, wintypes, u, _ = ventana._win()
        try: u.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))  # PER_MONITOR_AWARE_V2, solo este hilo
        except (AttributeError, OSError): pass
        u.GetWindowLongW.restype = u.SetWindowLongW.restype = ctypes.c_long
        hwnd, fin = None, time.time() + 15
        while self.on and proc.poll() is None and not hwnd and time.time() < fin:
            hs = ventana.ventanas(proc.pid); hwnd = hs[0] if hs else None; time.sleep(PASO)
        if not hwnd: return
        pid_panel, ultimo, mostrado = proc.pid, None, None
        r, mi, pid = wintypes.RECT(), (ctypes.c_long * 10)(), wintypes.DWORD()  # MONITORINFO: cbSize, rcMonitor, rcWork, flags
        while self.on and proc.poll() is None:
            s = u.GetWindowLongW(hwnd, -16)
            if s & (WS_CAPTION | WS_THICKFRAME):  # Edge puede volver a ponerle el marco: se quita otra vez
                u.SetWindowLongW(hwnd, -16, s & ~(WS_CAPTION | WS_THICKFRAME))
                u.SetWindowLongW(hwnd, -20, (u.GetWindowLongW(hwnd, -20) | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW)
                u.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_FRAMECHANGED | SWP_NOMOVE_SIZE | SWP_NOACTIVATE | 0x4); ultimo = None
            cli = u.FindWindowW("RCLIENT", None)
            ok = bool(cli) and u.IsWindowVisible(cli) and u.GetWindowRect(cli, ctypes.byref(r))
            pid_cli = (u.GetWindowThreadProcessId(cli, ctypes.byref(pid)), pid.value)[1] if ok else None
            frente = u.GetForegroundWindow(); u.GetWindowThreadProcessId(frente, ctypes.byref(pid))
            if visible(ok, ok and u.IsIconic(cli), pid.value, pid_cli, pid_panel):
                mi[0] = ctypes.sizeof(mi); u.GetMonitorInfoW(u.MonitorFromWindow(cli, 2), ctypes.byref(mi))  # 2 = el más cercano
                try: esc = u.GetDpiForWindow(cli) / 96 or 1
                except (AttributeError, OSError): esc = 1
                donde = lugar((r.left, r.top, r.right, r.bottom), tuple(mi[5:9]), round(ANCHO * esc))
                if donde != ultimo or not mostrado:
                    u.SetWindowPos(hwnd, -1, *donde, SWP_NOACTIVATE | SWP_SHOWWINDOW); ultimo, mostrado = donde, True  # -1 = TOPMOST: encima del cliente
            elif mostrado is not False:
                u.ShowWindow(hwnd, 0); mostrado = False  # SW_HIDE
            time.sleep(PASO)


PANEL = Panel()
