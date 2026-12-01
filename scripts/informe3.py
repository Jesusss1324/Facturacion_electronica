"""Informe 3 con las cinco secciones y la composición del Informe 2."""
from datetime import datetime
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Table, TableStyle

NAVY = colors.HexColor('#112d49')
TEAL = colors.HexColor('#0b8f80')
AMBER = colors.HexColor('#b76a06')
INK = colors.HexColor('#20334a')
MUTED = colors.HexColor('#5c6d80')
LINE = colors.HexColor('#cfdae6')
PALE = colors.HexColor('#eff5fa')
LEFT, RIGHT = 42, A4[0]-42
WIDTH = RIGHT-LEFT


def generar_informe(result, output):
    output = Path(output)
    fonts = Path('C:/Windows/Fonts')
    if (fonts/'arial.ttf').exists():
        for name, filename in (('Informe', 'arial.ttf'), ('InformeBold', 'arialbd.ttf')):
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(fonts/filename)))
        normal, bold = 'Informe', 'InformeBold'
        pdfmetrics.registerFontFamily('Informe', normal='Informe', bold='InformeBold')
    else:
        normal, bold = 'Helvetica', 'Helvetica-Bold'
    styles = {
        'cell': ParagraphStyle('cell', fontName=normal, fontSize=8, leading=10.2, textColor=INK),
        'small': ParagraphStyle('small', fontName=normal, fontSize=7.2, leading=9.3, textColor=MUTED),
        'body': ParagraphStyle('body', fontName=normal, fontSize=8.5, leading=11.7, textColor=INK),
        'head': ParagraphStyle('head', fontName=bold, fontSize=7.5, leading=9.4, textColor=colors.white),
    }
    samples = [json.loads((output/f'evidencia-e{t}-qr.json').read_text(encoding='utf-8')) for t in ('31','32')]
    date = datetime.strptime(result['fecha_local'], '%d/%m/%Y')
    path = output/f'Informe_3_Avances_y_Evidencias_{date:%Y-%m-%d}.pdf'
    pdf = canvas.Canvas(str(path), pagesize=A4)
    pdf.setTitle('Informe 3: Actividades y Avance - Proyecto e-CF')
    pdf.setAuthor('Proyecto Facturación e-CF - UNPHU')
    pdf.setSubject('Continuidad del Informe 2: circuito local, seguridad, configuración y evidencias verificadas')

    def paragraph(text, x, y, width=WIDTH, style='body', prefix=None):
        content=escape(text).replace('\n','<br/>')
        if prefix:
            content='<b>'+escape(prefix)+'</b> '+content
        item=Paragraph(content, styles[style])
        _, height=item.wrap(width, 1000)
        item.drawOn(pdf,x,y-height)
        return y-height

    def section(number, title, y):
        pdf.setFillColor(INK)
        pdf.setFont(bold,10)
        pdf.drawString(LEFT,y,f'{number}. {title}')
        pdf.setStrokeColor(LINE)
        pdf.line(LEFT,y-6,RIGHT,y-6)
        return y-16

    def table(headers, rows, widths, y, state_column=None):
        data=[[Paragraph(escape(x).replace('\n','<br/>'),styles['head']) for x in headers]]
        data.extend([[Paragraph(escape(str(x)).replace('\n','<br/>'),styles['cell']) for x in row] for row in rows])
        item=Table(data,colWidths=widths,hAlign='LEFT')
        commands=[('BACKGROUND',(0,0),(-1,0),NAVY),('VALIGN',(0,0),(-1,-1),'TOP'),
            ('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),
            ('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4),
            ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f5f8fb')]),
            ('LINEBELOW',(0,0),(-1,-1),.35,LINE)]
        if state_column is not None:
            commands.append(('BACKGROUND',(state_column,1),(state_column,-1),colors.HexColor('#e8f7f1')))
        item.setStyle(TableStyle(commands))
        _, height=item.wrap(WIDTH,1000)
        if y-height < 44:
            raise RuntimeError(f'La tabla excede la página: {headers[0]} / {y-height:.1f}')
        item.drawOn(pdf,LEFT,y-height)
        return y-height

    def footer(page):
        pdf.setStrokeColor(LINE)
        pdf.line(LEFT,33,RIGHT,33)
        pdf.setFillColor(MUTED)
        pdf.setFont(normal,6.8)
        pdf.drawString(LEFT,21,'Sistema Web Facturación Electrónica e-CF v1.0 - UNPHU | Entorno local')
        pdf.drawRightString(RIGHT,21,f'Página {page} de 2')

    # Página 1: misma cabecera, indicadores, línea de tiempo y tareas cerradas.
    pdf.setFillColor(NAVY)
    pdf.roundRect(LEFT,748,WIDTH,56,4,fill=1,stroke=0)
    pdf.setFillColor(colors.white)
    pdf.setFont(bold,15)
    pdf.drawString(LEFT+13,781,'INFORME 3: ACTIVIDADES Y AVANCE')
    pdf.setFont(normal,7.4)
    pdf.drawString(LEFT+13,765,'Sistema Web de Facturación Electrónica sin Fines de Lucro (e-CF v1.0) - INF-386-02 (UNPHU)')
    gap=8
    tile=(WIDTH-3*gap)/4
    metadata=[('PROYECTO Y GRUPO','Facturación e-CF v1.0'),('FECHA DE CORTE',f'{date:%d} noviembre {date:%Y}'),
              ('ESTADO GLOBAL','VERDE: circuito local'),('FACILITADOR','Mario Vinicio Mesa')]
    for i,(label,value) in enumerate(metadata):
        x=LEFT+i*(tile+gap)
        pdf.setFillColor(PALE)
        pdf.roundRect(x,704,tile,36,3,fill=1,stroke=0)
        pdf.setFillColor(MUTED)
        pdf.setFont(bold,6.1)
        pdf.drawString(x+7,728,label)
        pdf.setFillColor(TEAL if i==2 else INK)
        pdf.setFont(bold,7.5)
        pdf.drawString(x+7,715,value)
    stats=[('20','TAREAS TRAZABLES',NAVY),('19','COMPLETADAS (95%)',TEAL),
           ('1','EN CURSO (5%)',AMBER),('0','PRÓXIMAS SIN INICIAR',colors.HexColor('#3370c8'))]
    for i,(value,label,color) in enumerate(stats):
        x=LEFT+i*(tile+gap)
        pdf.setStrokeColor(color)
        pdf.setFillColor(colors.white)
        pdf.roundRect(x,651,tile,45,4,fill=1,stroke=1)
        pdf.setFillColor(color)
        pdf.setFont(bold,19)
        pdf.drawCentredString(x+tile/2,675,value)
        pdf.setFont(bold,6.3)
        pdf.drawCentredString(x+tile/2,662,label)
    y=section('1','Línea de Tiempo por Fases de Desarrollo',634)
    y=table(['Fase del proyecto','01-21 Oct','22-27 Oct','28 Oct-09 Nov','10-17 Nov\nCorte actual'],[
        ('1. Análisis y requerimientos DGII','100%','100%','100%','100% / perfil local'),
        ('2. Maquetación UI frontend','100%','100%','100%','100% / ampliada'),
        ('3. Persistencia SQLite y datos','-','50%','100%','100%'),
        ('4. Emisión, PDF/QR y borradores','-','40%','100%','100% / QR probado'),
        ('5. Firma XML-DSig y mock DGII','-','30%','65% / atraso','100% / local'),
        ('6. Worker y concurrencia','-','-','80%','100% / recuperable'),
        ('7. Documentación y defensa','-','-','Prevista','Guías listas;\ndefensa abierta'),
    ],[168,63,66,103,WIDTH-400],y)
    y-=17
    y=section('2','Detalle de Tareas Completadas',y)
    y=paragraph('Base conciliada: el Informe 2 detalló 15 IDs (T-01 a T-15), aunque su cabecera indicó 16. Se añaden T-16 a T-20: 20 tareas trazables. El porcentaje mide este alcance local.',LEFT,y,style='small')-8
    original=[
        ('T-01','Requerimientos del perfil E31/E32','Leidy Abad','Cerrada','Reglas y alcance documentados'),
        ('T-02','Diseño relacional SQLite','Jesús Romero','Cerrada','Integridad y relaciones verificadas'),
        ('T-03','Login y navegación principal','Ismael Batista','Cerrada','Acceso real y menú por perfil'),
        ('T-04','Migración y persistencia SQLite','Equipo completo','Cerrada','Migraciones; demo retirado del uso'),
        ('T-05','XML, PDF multipágina y QR','Leidy Abad','Cerrada','PDF/QR E31 y E32 regenerados'),
        ('T-06','Construcción segura del XML','Jesús Romero','Cerrada','Escape, XSD y XML persistido'),
        ('T-07','Borradores y control de doble clic','Ismael Batista','Cerrada','Bloqueo y emisión idempotente'),
        ('T-08','Reserva atómica E31/E32 y vínculo 1:1','Jesús Romero','Cerrada','Concurrencia sin otra reserva'),
        ('T-09','Emisor guardado en base de datos','Ismael Batista','Cerrada','Datos e instantáneas históricas'),
        ('T-10','Worker periódico en segundo plano','Ismael Batista','Cerrada','Cola persistente y consultas HTTP'),
        ('T-11','XML-DSig y certificados X.509','Jesús Romero','Cerrada','RSA-SHA256 y confianza explícita'),
        ('T-12','Recuperación al reiniciar','Ismael Batista','Cerrada','Respeta bloqueos aún vigentes'),
        ('T-13','Tratamiento de envíos inciertos','Jesús / Leidy','Cerrada','Consulta antes de retransmitir'),
        ('T-14','Pruebas integrales E2E','Equipo completo','Cerrada',f"{result['pruebas']} pruebas; 11 escenarios HTTP"),
    ]
    y=table(['ID','Actividad / tarea específica','Responsable','Estado','Evidencia / entregable'],original,
            [31,178,77,54,WIDTH-340],y,state_column=3)
    footer(1)
    pdf.showPage()

    # Página 2: ampliaciones, pendientes, hitos/riesgos y responsabilidades.
    pdf.setFillColor(NAVY)
    pdf.setFont(bold,11)
    pdf.drawString(LEFT,803,'INFORME 3 | CONTINUIDAD DEL INFORME 2')
    pdf.setFillColor(MUTED)
    pdf.setFont(normal,7.5)
    pdf.drawRightString(RIGHT,787,f'Corte: {result["fecha_local"]} | Evidencias locales')
    y=section('2','Tareas Completadas: Ampliaciones del Alcance',768)
    y=table(['ID','Actividad / tarea específica','Responsable','Estado','Evidencia / entregable'],[
        ('T-16','Usuarios reales y permisos','Equipo completo','Cerrada','Roles, sesiones y contraseñas'),
        ('T-17','Configuración del sistema','Equipo completo','Cerrada','Emisor, rangos y auditoría'),
        ('T-18','Respaldo y restauración','Equipo completo','Cerrada','Cifrado y recuperación comprobada'),
        ('T-19','Consistencia y trazabilidad histórica','Equipo completo','Cerrada','Instantáneas; estados y CSV'),
        ('T-20','Preparación de negocio nuevo','Equipo completo','Cerrada','Limpieza, rollback y no recarga demo'),
    ],[31,178,77,54,WIDTH-340],y,state_column=3)-18
    y=section('3','Tareas en Desarrollo, Atrasos y Pendientes',y)
    y=table(['ID','Actividad / tarea específica','Responsable','Estado','Próximo paso / observación'],[
        ('T-15','README, manuales y defensa','Leidy Abad','En curso','Guías actualizadas. Falta evidencia de cierre de ensayo y defensa ante el facilitador.'),
    ],[31,145,77,58,WIDTH-311],y)-17
    y=section('4','Resumen de Hitos Críticos y Gestión de Riesgos / Atrasos',y)
    state=result.get('estado_instalacion',{})
    installation=(f"Instalación habitual: {state.get('clientes',0)} clientes, {state.get('facturas',0)} facturas, "
                  f"{state.get('borradores',0)} borradores y {state.get('recepciones_mock',0)} recepciones. ")
    if not state.get('emisor_configurado',False):
        installation+='Emisor en blanco; configurar administrador, empresa, firma, padrón y rangos antes de emitir. Contadores locales en 1 y desactivados.'
    else:
        installation+='La configuración y el estado vigentes se conservan en el manifiesto de esta ejecución.'
    checks=[]
    for sample in samples:
        codes={c['codigo']:c['estado'] for c in sample['comprobaciones']}
        ok=all(codes.get(code)=='correcto' for code in ('FIRMA','XSD_COMPLETO'))
        checks.append(f"E{sample['tipo']}: {sample['paginas_pdf']} pág., QR HTTP {sample['consulta_http']}, firma/XSD {'OK' if ok else 'revisar'}")
    bullets=[
        ('Cierre del atraso T-11.', 'Firma XML-DSig RSA-SHA256, certificado de desarrollo, XSD completo y verificación por el mock. El resultado es validado_con_firma, sin aprobación fiscal DGII.'),
        ('Resiliencia cerrada.', 'Worker, reinicios y entrega incierta conservan XML, número y TrackId. Sólo una consulta «No recibido» habilita reenviar los mismos bytes.'),
        ('Evidencias regeneradas.', '; '.join(checks)+'. QR leído desde el PDF rasterizado y consultado durante la prueba. Las URL temporales dejan de responder al cerrar la instalación de pruebas.'),
        ('Acceso y configuración.', 'Administrador, emisor y consulta con cuentas SQL; controles de permiso, CSRF, revocación de sesiones y cambios auditados. Se impiden contadores antiguos y formularios desactualizados.'),
        ('Respaldo y nueva instalación.', 'Copia cifrada AES-256-GCM, verificación y restauración en carpeta nueva; recuperación E2E con cuentas y documentos. '+installation),
        ('Riesgos y límites.', 'Pendientes fuera del circuito local: conexión/certificación oficial DGII, RFCE, certificados oficiales y empaquetado Windows. Las pruebas HTTP no ejecutan JavaScript en un navegador.'),
    ]
    for heading,text in bullets:
        y=paragraph(text,LEFT,y,style='body',prefix=heading)-6
    y-=5
    y=section('5','Asignación de Responsabilidades y Estado del Equipo',y)
    y=table(['Integrante del equipo','Área de enfoque principal','Estado de asignación'],[
        ('Leidy Abad (22-1459)','PDF/QR, README y documentación','Frente local validado; preparar defensa'),
        ('Jesús Romero (22-1337)','XML, secuencias y firma XML-DSig','Atraso de firma cerrado en entorno local'),
        ('Ismael Batista (23-0669)','SQLite, interfaz, worker y recuperación','Frente local validado; apoyar cierre'),
    ],[134,190,WIDTH-324],y)-9
    y=paragraph('Se mantiene la asignación académica del Informe 2; las ampliaciones se registran al equipo completo.\n'
        f"Verificación: {result['pruebas']} pruebas OK en {result['segundos']:.3f} s. Muestras, XML firmados, huellas y comprobaciones completas en evidencia-e31-qr.json y evidencia-e32-qr.json; registro en pruebas-completas.log.",LEFT,y,style='small')
    if y<43:
        raise RuntimeError(f'El contenido final excede el pie: {y:.1f}')
    footer(2)
    pdf.save()
    return path
