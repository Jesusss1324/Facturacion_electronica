"""Punto de entrada del único Facturacion.exe, también ejecutable desde Python."""
import argparse
import logging
import sys
import time
import webbrowser

from desktop.bootstrap import configure_environment, default_directory, setup_logging


def main(argv=None):
    parser = argparse.ArgumentParser(description='Facturación Electrónica · instalación local')
    parser.add_argument('--data-dir', default=str(default_directory()))
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--entity-port', type=int, default=8001)
    parser.add_argument('--headless', action='store_true', help='Iniciar sin ventana de control.')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--stop', action='store_true', help='Cerrar la instalación abierta en esta carpeta de datos.')
    parser.add_argument('--service', choices=['facturacion', 'entidad'], help=argparse.SUPPRESS)
    parser.add_argument('--parent-pid', type=int, help=argparse.SUPPRESS)
    parser.add_argument('--run-id', help=argparse.SUPPRESS)
    parser.add_argument('--manage', nargs=argparse.REMAINDER, help='Ejecutar una herramienta de mantenimiento.')
    args = parser.parse_args(argv)
    root = configure_environment(args.data_dir, args.port, args.entity_port, entity=args.service == 'entidad')
    setup_logging(root, args.service or ('herramientas' if args.manage else 'lanzador'))
    try:
        if args.service:
            if not args.parent_pid or not args.run_id:
                raise ValueError('El servicio debe iniciarse mediante el lanzador.')
            from desktop.service import run_service
            return run_service(root, args.service, args.port, args.entity_port, args.parent_pid, args.run_id) or 0
        if args.manage:
            from django.core.management import execute_from_command_line
            allowed = {'check', 'showmigrations', 'crear_certificado_desarrollo', 'confiar_certificado',
                       'respaldar_instalacion', 'verificar_respaldo', 'restaurar_instalacion', 'generar_clave_respaldo'}
            if args.manage[0] not in allowed or any(a.startswith('--settings') for a in args.manage):
                raise ValueError('Herramienta no disponible en el ejecutable.')
            if args.manage[0] in {'respaldar_instalacion', 'verificar_respaldo', 'restaurar_instalacion'} and '--clave-archivo' not in args.manage:
                raise ValueError('En el ejecutable se requiere --clave-archivo para evitar solicitudes de consola.')
            execute_from_command_line(['Facturacion.exe', *args.manage])
            return 0
        from desktop.supervisor import InstallationLock, Supervisor, request, running_installation
        if args.stop:
            data = running_installation(root, timeout=3)
            request(data['facturacion'] + '/_desktop/shutdown', token=data['token'])
            return 0
        lock = InstallationLock(root)
        if not lock.acquire():
            data = running_installation(root)
            if not args.no_browser:
                webbrowser.open(data['facturacion'] + '/acceso/iniciar-sesion/')
            return 0
        supervisor = Supervisor(root, args.port, args.entity_port)
        try:
            if args.headless:
                supervisor.start()
                if not args.no_browser:
                    webbrowser.open(supervisor.urls['facturacion'] + '/acceso/iniciar-sesion/')
                while supervisor.poll():
                    time.sleep(.3)
                return 0
            from desktop.window import show_window
            return show_window(supervisor, open_browser=not args.no_browser)
        finally:
            supervisor.close()
            lock.close()
    except KeyboardInterrupt:
        return 0
    except Exception:
        logging.exception('No se pudo completar la operación.')
        if not args.headless and not args.service and not args.manage and not args.stop:
            from tkinter import messagebox
            messagebox.showerror('Facturación Electrónica', f'No se pudo iniciar. Revisa los registros en:\n{root / "logs"}')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
