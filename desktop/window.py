"""Control del programa; la preparación del mock y la firma es automática."""
import os
import queue
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import webbrowser



def show_window(supervisor, *, open_browser=True):
    window = tk.Tk()
    window.title('Facturación Electrónica')
    window.geometry('620x380')
    window.minsize(600, 380)
    events = queue.Queue()
    status = tk.StringVar(value='Preparando el inicio...')
    panel = ttk.Frame(window, padding=24)
    panel.pack(fill='both', expand=True)
    ttk.Label(panel, text='Facturación Electrónica', font=('Segoe UI', 17, 'bold')).pack(anchor='w')
    ttk.Label(panel, textvariable=status, wraplength=520).pack(anchor='w', pady=(14, 18))
    buttons = ttk.Frame(panel)
    buttons.pack(fill='x')
    app = ttk.Button(buttons, text='Abrir facturación', state='disabled',
                     command=lambda: webbrowser.open(supervisor.urls['facturacion'] + '/acceso/iniciar-sesion/'))
    app.grid(row=0, column=0, padx=(0, 10), pady=6, sticky='ew')
    buttons.columnconfigure((0, 1), weight=1)
    ready, closing, failed = False, False, False

    def open_folder():
        os.startfile(str(supervisor.root))
    ttk.Button(buttons, text='Abrir carpeta de datos', command=open_folder).grid(row=0, column=1, pady=6, sticky='ew')
    ttk.Label(panel, text='Al ingresar por primera vez, crea tu administrador y completa los datos de tu empresa.',
              wraplength=520).pack(anchor='w', pady=(12, 6))
    ttk.Label(panel, text='Cerrar el navegador mantiene los servicios abiertos. “Cerrar todo” los detiene.',
              wraplength=520).pack(anchor='w', pady=6)

    def close():
        nonlocal closing
        if closing:
            return
        closing = True
        status.set('Cerrando el programa...')
        for button in (app, exit_button):
            button.config(state='disabled')
        def work():
            supervisor.close()
            events.put(('closed', None))
        threading.Thread(target=work, daemon=True).start()

    exit_button = ttk.Button(panel, text='Cerrar todo', command=close)
    exit_button.pack(anchor='e', pady=(14, 0))
    window.protocol('WM_DELETE_WINDOW', close)

    def start():
        try:
            supervisor.start(lambda text: events.put(('status', text)))
            events.put(('ready', None))
        except Exception as error:
            import logging
            logging.exception('Falló el arranque de escritorio.')
            events.put(('error', str(error)))

    def poll():
        nonlocal ready, failed
        try:
            while True:
                kind, value = events.get_nowait()
                if kind == 'status' and not closing:
                    status.set(value)
                elif kind == 'ready' and not closing:
                    ready = True
                    for button in (app,):
                        button.config(state='normal')
                    if open_browser:
                        webbrowser.open(supervisor.urls['facturacion'] + '/acceso/iniciar-sesion/')
                elif kind == 'error' and not closing:
                    failed = True
                    status.set(value)
                    ready = False
                    threading.Thread(target=supervisor.close, daemon=True).start()
                    messagebox.showerror('No se pudo iniciar', value, parent=window)
                elif kind == 'closed':
                    window.destroy()
                    return
        except queue.Empty:
            pass
        if ready and not closing:
            try:
                if not supervisor.poll():
                    close()
            except Exception as error:
                failed = True
                messagebox.showerror('Se detuvo un servicio', str(error), parent=window)
                close()
        window.after(300, poll)

    threading.Thread(target=start, daemon=True).start()
    window.after(100, poll)
    window.mainloop()
    return 1 if failed else 0
