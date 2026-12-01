"""Instala en una carpeta temporal y usa un AppId y accesos directos exclusivos.

Comprueba el programa instalado, la protección mientras está abierto, la
actualización y la conservación de datos al desinstalar y reinstalar.
"""
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
import winreg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'scripts'))
from build_installer import build
from desktop.supervisor import request
from frontend_data.e2e_support import Http


def wait(condition, label, timeout=40):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if condition():
                return
        except (OSError, ValueError, KeyError):
            pass
        time.sleep(.2)
    raise AssertionError(label)


def fingerprint(root):
    files = [root/'facturacion.sqlite3', root/'entidad.sqlite3', root/'django-secret.key', root/'entidad-api.key']
    files += list((root/'firma').glob('*')) + list((root/'confianza').glob('*'))
    return {str(p.relative_to(root)):sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}


def registry(identifier):
    key = r'Software\Microsoft\Windows\CurrentVersion\Uninstall' + '\\' + identifier + '_is1'
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
            return {field:winreg.QueryValueEx(handle, field)[0] for field in ('DisplayVersion','InstallLocation','UninstallString')}
    except FileNotFoundError:
        return None


def shortcut_locations(name):
    script = "$n=$env:FACTURACION_TEST_SHORTCUT; @([Environment]::GetFolderPath('DesktopDirectory'),[Environment]::GetFolderPath('Programs')) | ForEach-Object { Join-Path $_ ($n+'.lnk') } | ConvertTo-Json -Compress"
    result = subprocess.run(['powershell.exe','-NoProfile','-Command',script],
        env=dict(os.environ, FACTURACION_TEST_SHORTCUT=name), capture_output=True, text=True, encoding='utf-8', check=True)
    return [Path(p) for p in json.loads(result.stdout)]


def check_shortcuts(paths, executable):
    for path in paths:
        assert path.is_file(), f'Falta el acceso directo {path}'
        script = "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:FACTURACION_TEST_LINK); @{target=$s.TargetPath;directory=$s.WorkingDirectory} | ConvertTo-Json -Compress"
        result = subprocess.run(['powershell.exe','-NoProfile','-Command',script], capture_output=True,
            env=dict(os.environ, FACTURACION_TEST_LINK=str(path)), text=True, encoding='utf-8', check=True)
        link = json.loads(result.stdout)
        assert Path(link['target']).resolve() == executable.resolve(), link
        assert Path(link['directory']).resolve() == executable.parent.resolve(), link


def main():
    (ROOT/'tmp').mkdir(exist_ok=True)
    trial = Path(tempfile.mkdtemp(prefix='instalador-prueba-',dir=ROOT/'tmp'))
    token = uuid4().hex[:12]
    identifier = 'FacturacionElectronica.Prueba.'+token
    shortcut = 'Facturacion - Prueba '+token
    installed = trial/'Programa instalado'
    executable = installed/'Facturacion.exe'
    output = trial/'paquete'
    paths = shortcut_locations(shortcut)
    assert not any(p.exists() for p in paths), 'No se sustituirán accesos directos existentes.'
    assert registry(identifier) is None
    version = json.loads((ROOT/'dist/instalador.json').read_text(encoding='utf-8'))['version']
    parts = version.split('.')
    parts[-1] = str(int(parts[-1]) + 1)
    update_version = '.'.join(parts)
    # Usar exactamente la especificación de producción con identidad de prueba.
    installer = build(app_version=version, output=output, identifier=identifier, shortcut=shortcut, install_dir=installed)
    checks = []
    process = None
    data_root = None
    def record(label):
        checks.append(label)
        print('OK:',label,flush=True)
    def run_setup(log, expected=0):
        result=subprocess.run([str(installer),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
            '/NOCANCEL',f'/DIR={installed}',f'/LOG={trial/log}'],timeout=90)
        assert result.returncode==expected, (log,result.returncode)
    def uninstall():
        current=registry(identifier)
        if current:
            uninstaller=Path(current['UninstallString'].strip('"'))
            subprocess.run([str(uninstaller),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
                f'/LOG={trial/"desinstalacion.log"}'],check=True,timeout=60)
            wait(lambda:not executable.exists() and registry(identifier) is None,'No terminó la desinstalación.')
    def start():
        nonlocal process
        with socket.socket() as a,socket.socket() as b:
            a.bind(('127.0.0.1',0));b.bind(('127.0.0.1',0))
            ports=(a.getsockname()[1],b.getsockname()[1])
        args=[str(executable),'--data-dir',str(data_root),'--port',str(ports[0]),
              '--entity-port',str(ports[1]),'--headless','--no-browser']
        process=subprocess.Popen(args,creationflags=subprocess.CREATE_NO_WINDOW)
        def ready():
            if process.poll() is not None:
                raise AssertionError('El programa instalado terminó durante el arranque.')
            data=json.loads((data_root/'desktop.json').read_text())
            return all(request(data[role]+'/_desktop/health')['ejecucion']==data['ejecucion']
                       for role in ('facturacion','entidad'))
        wait(ready,'No arrancó la instalación después de actualizar.',timeout=120)
        return json.loads((data_root/'desktop.json').read_text())
    def stop():
        nonlocal process
        if process and process.poll() is None:
            subprocess.run([str(executable),'--data-dir',str(data_root),'--stop'],check=True,timeout=30)
            assert process.wait(timeout=45)==0
        process=None
    try:
        run_setup('instalacion.log')
        assert sha256(executable.read_bytes()).hexdigest()==sha256((ROOT/'dist/Facturacion.exe').read_bytes()).hexdigest()
        assert registry(identifier)['DisplayVersion']==version
        check_shortcuts(paths,executable)
        record('Instalación por usuario y accesos directos de escritorio/Inicio con destino correcto')
        subprocess.run([sys.executable,str(ROOT/'scripts/smoke_windows.py'),'--exe',str(executable)],check=True,timeout=360)
        functional=json.loads((ROOT/'output/windows/prueba-programa-instalado.json').read_text(encoding='utf-8'))
        data_root=Path(functional['instalacion_temporal'])
        record('Programa instalado: administrador, E31/E32, firma, XML/PDF/QR, reinicio y respaldos')
        before=fingerprint(data_root)
        assert len(before)>=8, 'Faltan los datos y certificados de prueba.'
        data=start()
        result=subprocess.run([str(installer),'/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART',
            f'/LOG={trial/"bloqueo-programa-abierto.log"}'],timeout=25)
        assert result.returncode!=0, 'El instalador no bloqueó el programa abierto.'
        assert request(data['facturacion']+'/_desktop/health')['ejecucion']==data['ejecucion']
        record('Impide actualizar mientras el programa está abierto, sin terminar sus servicios')
        stop()
        before=fingerprint(data_root)
        build(app_version=update_version,output=output,identifier=identifier,shortcut=shortcut,install_dir=installed)
        run_setup('actualizacion.log')
        assert registry(identifier)['DisplayVersion']==update_version
        assert fingerprint(data_root)==before
        check_shortcuts(paths,executable)
        record('Actualización conserva las dos bases, usuarios, XML, secuencias y certificados')
        data=start()
        web=Http(data['facturacion'])
        assert web.get('/acceso/iniciar-sesion/').status==200
        assert web.post('/acceso/iniciar-sesion/',{'username':'operador-prueba','password':'Prueba-Ejecutable!2038-segura'}).status==302
        assert web.get('/inicio/').status==200
        record('La cuenta y la aplicación siguen funcionando después de actualizar')
        stop()
        before=fingerprint(data_root)
        uninstall()
        assert not any(p.exists() for p in paths)
        assert fingerprint(data_root)==before
        record('Desinstalación elimina programa y accesos directos, conservando todos los datos y certificados')
        run_setup('reinstalacion.log')
        assert fingerprint(data_root)==before
        check_shortcuts(paths,executable)
        data=start()
        web=Http(data['facturacion'])
        assert web.get('/acceso/iniciar-sesion/').status==200
        assert web.post('/acceso/iniciar-sesion/',{'username':'operador-prueba','password':'Prueba-Ejecutable!2038-segura'}).status==302
        assert web.get('/inicio/').status==200
        stop()
        record('Reinstalación recupera la misma información comercial sin sobrescribirla')
        report={'resultado':'correcto','carpeta_prueba':str(trial),'datos_prueba':str(data_root),
            'ejecutable_sha256':sha256(executable.read_bytes()).hexdigest(),'comprobaciones':checks,
            'aislamiento':'AppId y accesos directos exclusivos de prueba; sin alterar la instalación habitual'}
        (ROOT/'output/windows/prueba-instalador.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print('Verificación del instalador terminada:',trial,flush=True)
    finally:
        stop()
        uninstall()


if __name__=='__main__':
    main()
