from sqlalchemy.orm import selectinload
from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app, Response, jsonify, abort
from flask_login import login_required, current_user
from models.cliente import Cliente
from models.asistencia import Asistencia
from models.pago import Pago
from models.noticia import Noticia
from models.configuracion_recordatorio import ConfiguracionRecordatorio
from models.recordatorio_enviado import RecordatorioEnviado
from models.mensaje import Mensaje
from models.solicitud_validacion import SolicitudValidacion
from models.admin import Admin
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
from PIL import Image
from services.qr_service import generate_qr_code
from services.notification_service import send_telegram
from services.mensajeria import crear_mensaje
from services.permisos import es_super, secciones_de, seccion_de_endpoint, SECCIONES, SECCION_KEYS
from services.foto_service import cliente_photo_response
from services.timeutil import local_now
from extensions import db
from datetime import datetime, timedelta
import io
import os
import base64
import json

admin_bp = Blueprint('admin', __name__)

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}


def _parse_date(raw):
    if not raw:
        return None
    try:
        return datetime.strptime(raw.strip(), '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return None


def _parse_float(raw, default=0.0):
    try:
        return float(str(raw).replace(',', '').strip())
    except (ValueError, TypeError):
        return default


def _parse_int(raw, default=None):
    try:
        return int(raw)
    except (ValueError, TypeError):
        return default

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def admin_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not hasattr(current_user, 'rol'):
            flash('Acceso no autorizado', 'error')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function

@admin_bp.before_request
def _guard_seccion():
    if not current_user.is_authenticated:
        return None
    if not hasattr(current_user, 'rol'):
        abort(403)
    if es_super(current_user):
        return None
    key = seccion_de_endpoint(request.endpoint)
    if key is None:
        abort(403)
    if key not in secciones_de(current_user):
        abort(403)
    return None

@admin_bp.route('/dashboard')
@login_required
@admin_required
def dashboard():
    hoy = local_now().date()
    total_clientes = Cliente.query.filter_by(activo=True).count()
    membresias_activas = Cliente.query.filter(Cliente.fecha_fin_membresia >= hoy, Cliente.fecha_inicio_membresia <= hoy).count()
    membresias_vencidas = Cliente.query.filter(Cliente.fecha_fin_membresia < hoy).count()
    return render_template('admin/dashboard.html',
                         total_clientes=total_clientes,
                         membresias_activas=membresias_activas,
                         membresias_vencidas=membresias_vencidas)

@admin_bp.route('/clientes')
@login_required
@admin_required
def clientes():
    from services.table_pagination import paginate, is_ajax
    from services.table_sorting import apply_sort
    q = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    sort = request.args.get('sort', '').strip()
    sort_dir = request.args.get('dir', '').strip()

    COLUMNS = {
        'registro': Cliente.numero_registro,
        'nombre': Cliente.nombre_completo,
        'apodo': Cliente.nickname,
        'vigencia': Cliente.fecha_inicio_membresia,
        'estado': lambda d: (Cliente.fecha_fin_membresia.desc().nulls_last()
                             if d == 'desc'
                             else Cliente.fecha_fin_membresia.asc().nulls_last()),
    }
    active = sort in COLUMNS and sort_dir in ('asc', 'desc')
    sort_active = sort if active else ''
    sort_dir_active = sort_dir if active else ''

    query = Cliente.query.options(selectinload(Cliente.pagos))
    if active:
        query = apply_sort(query, sort, sort_dir, COLUMNS)
    else:
        query = query.order_by(Cliente.numero_registro)
    if q:
        like = f'%{q}%'
        query = query.filter(db.or_(
            Cliente.numero_registro.ilike(like),
            Cliente.nombre_completo.ilike(like),
            Cliente.nickname.ilike(like),
            Cliente.telefono.ilike(like),
        ))
    total, total_pages, clientes = paginate(query, page=page)

    if is_ajax():
        rows_html = render_template('admin/_table_rows.html', clientes=clientes)
        thead_html = render_template('admin/_clientes_thead.html',
                                     sort=sort_active, dir=sort_dir_active, q=q)
        return jsonify(html=rows_html, thead_html=thead_html,
                       total=total, total_pages=total_pages, page=page)

    return render_template('admin/clientes.html',
                           clientes=clientes, total=total,
                           total_pages=total_pages, page=page, q=q,
                           sort=sort_active, dir=sort_dir_active)

def _encode_jpeg(file, max_size):
    im = Image.open(file)
    im.thumbnail((max_size, max_size))
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGB')
    buf = io.BytesIO()
    im.save(buf, format='JPEG', quality=80, optimize=True)
    return buf.getvalue()


def save_photo(file, max_size=300):
    if file and file.filename and allowed_file(file.filename):
        try:
            return None, _encode_jpeg(file, max_size), 'image/jpeg'
        except Exception:
            return None, None, None
    return None, None, None


def resize_image_to_base64(file, max_size=1200):
    if not file or not file.filename:
        return None
    try:
        raw = _encode_jpeg(file, max_size)
        return 'data:image/jpeg;base64,' + base64.b64encode(raw).decode('ascii')
    except Exception:
        return None

@admin_bp.route('/foto/<int:id_cliente>')
@login_required
@admin_required
def foto_cliente(id_cliente):
    cliente = Cliente.query.get_or_404(id_cliente)
    return cliente_photo_response(cliente)

@admin_bp.route('/clientes/nuevo', methods=['GET', 'POST'])
@login_required
@admin_required
def nuevo_cliente():
    if request.method == 'POST':
        numero_registro = request.form.get('numero_registro', '').strip().upper()
        if not numero_registro:
            flash('El número de registro es obligatorio', 'error')
            return redirect(url_for('admin.nuevo_cliente'))
        
        if Cliente.query.filter_by(numero_registro=numero_registro).first():
            flash('El número de registro ya existe', 'error')
            return redirect(url_for('admin.nuevo_cliente'))
        
        password = generate_password_hash('cambiar123')
        
        foto_url = None
        foto_data = None
        foto_mime = None
        if 'foto' in request.files:
            foto_url, foto_data, foto_mime = save_photo(request.files['foto'])
        
        fecha_inicio = _parse_date(request.form.get('fecha_inicio'))
        fecha_fin_input = _parse_date(request.form.get('fecha_fin'))
        if fecha_inicio and not fecha_fin_input:
            fecha_fin = fecha_inicio + timedelta(days=30)
        else:
            fecha_fin = fecha_fin_input
        
        cliente = Cliente(
            numero_registro=numero_registro,
            nombre_completo=request.form.get('nombre_completo'),
            nickname=request.form.get('nickname'),
            telefono=request.form.get('telefono'),
            email=request.form.get('email'),
            fecha_nacimiento=_parse_date(request.form.get('fecha_nacimiento')),
            contacto_emergencia=request.form.get('contacto_emergencia'),
            lesiones_medicas=request.form.get('lesiones_medicas'),
            tipo_membresia=request.form.get('tipo_membresia'),
            empresa=request.form.get('empresa'),
            horario=request.form.get('horario'),
            fecha_inicio_membresia=fecha_inicio,
            fecha_fin_membresia=fecha_fin,
            usuario_login=numero_registro,
            password_hash=password,
            primer_login=True,
            foto_url=foto_url,
            foto_data=foto_data,
            foto_mime=foto_mime
        )
        
        db.session.add(cliente)
        db.session.commit()
        
        flash('Cliente creado exitosamente', 'success')
        return redirect(url_for('admin.clientes'))
    
    all_clientes = Cliente.query.all()

    def siguiente_registro(prefix):
        max_num = 0
        for c in all_clientes:
            if c.numero_registro and c.numero_registro.upper().startswith(prefix):
                try:
                    num = int(c.numero_registro[1:])
                except ValueError:
                    continue
                if num > max_num:
                    max_num = num
        return f"{prefix}{max_num + 1:03d}"

    next_registro = siguiente_registro('V')
    next_registro_a = siguiente_registro('A')

    return render_template('admin/cliente_form.html',
                           next_registro=next_registro,
                           next_registro_a=next_registro_a)

@admin_bp.route('/clientes/<int:id_cliente>/eliminar', methods=['POST'])
@login_required
@admin_required
def eliminar_cliente(id_cliente):
    cliente = Cliente.query.get_or_404(id_cliente)
    try:
        RecordatorioEnviado.query.filter_by(id_cliente=cliente.id_cliente).delete()
        Asistencia.query.filter_by(id_cliente=cliente.id_cliente).delete()
        Pago.query.filter_by(id_cliente=cliente.id_cliente).delete()
        Mensaje.query.filter_by(id_cliente=cliente.id_cliente).delete()
        SolicitudValidacion.query.filter_by(id_cliente=cliente.id_cliente).delete()
        db.session.flush()
        db.session.delete(cliente)
        db.session.commit()
        flash(f'Cliente {cliente.nombre_completo} eliminado', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al eliminar: {str(e)}', 'error')
    return redirect(url_for('admin.clientes'))

@admin_bp.route('/clientes/<int:id_cliente>/editar', methods=['GET', 'POST'])
@login_required
@admin_required
def editar_cliente(id_cliente):
    cliente = Cliente.query.get_or_404(id_cliente)
    
    if request.method == 'POST':
        cliente.nombre_completo = request.form.get('nombre_completo')
        cliente.nickname = request.form.get('nickname')
        cliente.telefono = request.form.get('telefono')
        cliente.email = request.form.get('email')
        cliente.fecha_nacimiento = _parse_date(request.form.get('fecha_nacimiento'))
        cliente.contacto_emergencia = request.form.get('contacto_emergencia')
        cliente.lesiones_medicas = request.form.get('lesiones_medicas')
        cliente.tipo_membresia = request.form.get('tipo_membresia')
        cliente.empresa = request.form.get('empresa')
        cliente.horario = request.form.get('horario')
        cliente.fecha_inicio_membresia = _parse_date(request.form.get('fecha_inicio'))
        cliente.fecha_fin_membresia = _parse_date(request.form.get('fecha_fin'))
        if cliente.fecha_inicio_membresia and not cliente.fecha_fin_membresia:
            cliente.fecha_fin_membresia = cliente.fecha_inicio_membresia + timedelta(days=30)
        
        if 'foto' in request.files and request.files['foto'].filename:
            _, foto_data, foto_mime = save_photo(request.files['foto'])
            if foto_data:
                cliente.foto_data = foto_data
                cliente.foto_mime = foto_mime
                cliente.foto_url = None
        
        db.session.commit()
        
        flash('Cliente actualizado', 'success')
        return redirect(url_for('admin.clientes'))
    
    return render_template('admin/cliente_form.html', cliente=cliente)

@admin_bp.route('/pagos')
@login_required
@admin_required
def pagos():
    from services.table_pagination import paginate, is_ajax
    from services.table_sorting import apply_sort
    q = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    sort = request.args.get('sort', '').strip()
    sort_dir = request.args.get('dir', '').strip()

    COLUMNS = {
        'fecha': Pago.fecha_pago,
        'monto': Pago.monto,
        'metodo': Pago.metodo_pago,
    }
    active = sort in COLUMNS and sort_dir in ('asc', 'desc')
    sort_active = sort if active else ''
    sort_dir_active = sort_dir if active else ''

    query = Pago.query.join(Cliente, Pago.id_cliente == Cliente.id_cliente)
    if active:
        query = apply_sort(query, sort, sort_dir, COLUMNS)
    else:
        query = query.order_by(Pago.fecha_pago.desc())
    if q:
        like = f'%{q}%'
        query = query.filter(db.or_(
            Cliente.numero_registro.ilike(like),
            Cliente.nombre_completo.ilike(like),
            Pago.concepto.ilike(like),
            Pago.metodo_pago.ilike(like),
        ))
    total, total_pages, pagos = paginate(query, page=page)
    if is_ajax():
        return jsonify(
            html=render_template('admin/_pago_rows.html', pagos=pagos),
            thead_html=render_template('admin/_pagos_thead.html',
                                       sort=sort_active, dir=sort_dir_active, q=q),
            total=total, total_pages=total_pages, page=page)
    return render_template('admin/pagos.html', pagos=pagos, total=total,
                           total_pages=total_pages, page=page, q=q,
                           sort=sort_active, dir=sort_dir_active)

@admin_bp.route('/pagos/nuevo', methods=['GET', 'POST'])
@login_required
@admin_required
def nuevo_pago():
    if request.method == 'POST':
        id_cliente = _parse_int(request.form.get('id_cliente'))
        fecha_pago = _parse_date(request.form.get('fecha_pago'))
        if id_cliente is None or fecha_pago is None:
            flash('Cliente y fecha de pago válidos son obligatorios', 'error')
            return redirect(url_for('admin.nuevo_pago'))
        cliente = Cliente.query.get_or_404(id_cliente)
        
        pago = Pago(
            id_cliente=id_cliente,
            monto=max(0.0, _parse_float(request.form.get('monto', 0))),
            fecha_pago=fecha_pago,
            metodo_pago=request.form.get('metodo_pago'),
            concepto=request.form.get('concepto')
        )
        
        db.session.add(pago)
        
        # Auto-update membership dates
        cliente.fecha_inicio_membresia = fecha_pago
        cliente.fecha_fin_membresia = fecha_pago + timedelta(days=30)
        
        db.session.commit()
        
        flash(f'Pago registrado. Membresía de {cliente.nombre_completo} actualizada hasta el {cliente.fecha_fin_membresia.strftime("%d/%m/%Y")}', 'success')
        return redirect(url_for('admin.pagos'))
    
    clientes = Cliente.query.order_by(Cliente.numero_registro).all()
    return render_template('admin/pago_form.html', clientes=clientes, today=local_now().strftime('%Y-%m-%d'), pago=None)

@admin_bp.route('/pagos/<int:id_pago>/editar', methods=['GET', 'POST'])
@login_required
@admin_required
def editar_pago(id_pago):
    pago = Pago.query.get_or_404(id_pago)
    if request.method == 'POST':
        id_cliente = _parse_int(request.form.get('id_cliente'))
        fecha_pago = _parse_date(request.form.get('fecha_pago'))
        if id_cliente is None or fecha_pago is None:
            flash('Cliente y fecha de pago válidos son obligatorios', 'error')
            return redirect(url_for('admin.editar_pago', id_pago=id_pago))
        Cliente.query.get_or_404(id_cliente)
        pago.id_cliente = id_cliente
        pago.monto = max(0.0, _parse_float(request.form.get('monto', 0)))
        pago.fecha_pago = fecha_pago
        pago.metodo_pago = request.form.get('metodo_pago')
        pago.concepto = request.form.get('concepto')
        db.session.commit()
        flash('Pago actualizado', 'success')
        return redirect(url_for('admin.pagos'))
    clientes = Cliente.query.order_by(Cliente.numero_registro).all()
    return render_template('admin/pago_form.html', clientes=clientes, pago=pago)

@admin_bp.route('/pagos/<int:id_pago>/eliminar', methods=['POST'])
@login_required
@admin_required
def eliminar_pago(id_pago):
    pago = Pago.query.get_or_404(id_pago)
    db.session.delete(pago)
    db.session.commit()
    flash('Pago eliminado', 'success')
    return redirect(url_for('admin.pagos'))

@admin_bp.route('/noticias')
@login_required
@admin_required
def noticias():
    from services.table_pagination import paginate, is_ajax
    from services.table_sorting import apply_sort
    q = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    sort = request.args.get('sort', '').strip()
    sort_dir = request.args.get('dir', '').strip()

    COLUMNS = {
        'fecha': Noticia.fecha_publicacion,
        'estado': lambda d: Noticia.activa.desc() if d == 'desc' else Noticia.activa.asc(),
    }
    active = sort in COLUMNS and sort_dir in ('asc', 'desc')
    sort_active = sort if active else ''
    sort_dir_active = sort_dir if active else ''

    query = Noticia.query
    if active:
        query = apply_sort(query, sort, sort_dir, COLUMNS)
    else:
        query = query.order_by(Noticia.fecha_publicacion.desc())
    if q:
        query = query.filter(Noticia.titulo.ilike(f'%{q}%'))
    total, total_pages, noticias = paginate(query, page=page)
    if is_ajax():
        return jsonify(
            html=render_template('admin/_noticia_rows.html', noticias=noticias),
            thead_html=render_template('admin/_noticias_thead.html',
                                       sort=sort_active, dir=sort_dir_active, q=q),
            total=total, total_pages=total_pages, page=page)
    return render_template('admin/noticias.html', noticias=noticias, total=total,
                           total_pages=total_pages, page=page, q=q,
                           sort=sort_active, dir=sort_dir_active)

@admin_bp.route('/noticias/<int:id_noticia>/imagen')
@login_required
@admin_required
def noticia_imagen(id_noticia):
    noticia = Noticia.query.get_or_404(id_noticia)
    if not noticia.imagen_data:
        return ('', 404)
    return Response(noticia.imagen_data, mimetype=noticia.imagen_mime or 'image/jpeg')

@admin_bp.route('/noticias/nueva', methods=['GET', 'POST'])
@login_required
@admin_required
def nueva_noticia():
    if request.method == 'POST':
        titulo = request.form.get('titulo')
        contenido = request.form.get('contenido')
        imagen_url = request.form.get('imagen_url')
        activa = request.form.get('activa') == 'on'
        
        _, img_data, img_mime = save_photo(request.files.get('imagen_file'), max_size=1200)
        
        noticia = Noticia(
            titulo=titulo,
            contenido=contenido,
            imagen_url=imagen_url if imagen_url else None,
            imagen_data=img_data,
            imagen_mime=img_mime,
            activa=activa
        )
        db.session.add(noticia)
        if img_data:
            db.session.flush()
            noticia.imagen_url = url_for('admin.noticia_imagen', id_noticia=noticia.id_noticia)
        db.session.commit()
        flash('Noticia creada exitosamente', 'success')
        return redirect(url_for('admin.noticias'))
    
    return render_template('admin/noticia_form.html', noticia=None, titulo='Nueva Noticia')

@admin_bp.route('/noticias/editar/<int:id_noticia>', methods=['GET', 'POST'])
@login_required
@admin_required
def editar_noticia(id_noticia):
    noticia = Noticia.query.get_or_404(id_noticia)
    
    if request.method == 'POST':
        noticia.titulo = request.form.get('titulo')
        noticia.contenido = request.form.get('contenido')
        noticia.activa = request.form.get('activa') == 'on'
        
        imagen_url = request.form.get('imagen_url')
        _, img_data, img_mime = save_photo(request.files.get('imagen_file'), max_size=1200)
        
        if img_data:
            noticia.imagen_data = img_data
            noticia.imagen_mime = img_mime
            noticia.imagen_url = url_for('admin.noticia_imagen', id_noticia=noticia.id_noticia)
        else:
            noticia.imagen_url = imagen_url if imagen_url else None
            if not imagen_url:
                noticia.imagen_data = None
                noticia.imagen_mime = None
        db.session.commit()
        flash('Noticia actualizada exitosamente', 'success')
        return redirect(url_for('admin.noticias'))
    
    return render_template('admin/noticia_form.html', noticia=noticia, titulo='Editar Noticia')

@admin_bp.route('/reportes')
@login_required
@admin_required
def reportes():
    return render_template('admin/reportes.html')

@admin_bp.route('/reportes/clientes/pdf')
@login_required
@admin_required
def reporte_clientes_pdf():
    from services.report_service import generate_clientes_pdf
    clientes = Cliente.query.order_by(Cliente.numero_registro).all()
    buffer = generate_clientes_pdf(clientes)
    return buffer.getvalue(), 200, {
        'Content-Type': 'application/pdf',
        'Content-Disposition': 'attachment; filename=reporte_clientes.pdf'
    }

@admin_bp.route('/reportes/clientes/excel')
@login_required
@admin_required
def reporte_clientes_excel():
    from services.report_service import generate_clientes_excel
    clientes = Cliente.query.order_by(Cliente.numero_registro).all()
    buffer = generate_clientes_excel(clientes)
    return buffer.getvalue(), 200, {
        'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'Content-Disposition': 'attachment; filename=reporte_clientes.xlsx'
    }

@admin_bp.route('/reportes/pagos/pdf')
@login_required
@admin_required
def reporte_pagos_pdf():
    from services.report_service import generate_pagos_pdf
    pagos = Pago.query.order_by(Pago.fecha_pago.desc()).all()
    buffer = generate_pagos_pdf(pagos)
    return buffer.getvalue(), 200, {
        'Content-Type': 'application/pdf',
        'Content-Disposition': 'attachment; filename=reporte_pagos.pdf'
    }

@admin_bp.route('/reportes/pagos/excel')
@login_required
@admin_required
def reporte_pagos_excel():
    from services.report_service import generate_pagos_excel
    pagos = Pago.query.order_by(Pago.fecha_pago.desc()).all()
    buffer = generate_pagos_excel(pagos)
    return buffer.getvalue(), 200, {
        'Content-Type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'Content-Disposition': 'attachment; filename=reporte_pagos.xlsx'
    }

@admin_bp.route('/clientes/<int:id_cliente>/qr')
@login_required
@admin_required
def cliente_qr(id_cliente):
    cliente = Cliente.query.get_or_404(id_cliente)
    qr_data = generate_qr_code(cliente.numero_registro)
    return render_template('admin/cliente_qr.html', cliente=cliente, qr_data=qr_data)

@admin_bp.route('/clientes/<int:id_cliente>/recordatorio', methods=['POST'])
@login_required
@admin_required
def enviar_recordatorio(id_cliente):
    try:
        cliente = Cliente.query.get_or_404(id_cliente)

        default_msg = (
            '¡Hola {nombre}! 💪 Tu membresía {tipo} vence en {días} días '
            '({fecha}). ¡Renueva pronto para seguir entrenando!'
        )

        try:
            config = ConfiguracionRecordatorio.get_config()
            mensaje_template = config.mensaje_recordatorio or default_msg
        except Exception:
            mensaje_template = default_msg

        mensaje = mensaje_template.format(
            nombre=cliente.nickname or cliente.nombre_completo,
            tipo=cliente.tipo_membresia or 'General',
            días=cliente.dias_para_vencer or 0,
            fecha=cliente.fecha_fin_membresia.strftime('%d/%m/%Y') if cliente.fecha_fin_membresia else 'N/A'
        )

        exitoso = send_telegram(mensaje)

        recordatorio = RecordatorioEnviado(
            id_cliente=cliente.id_cliente,
            tipo='manual',
            mensaje=mensaje,
            exitoso=exitoso
        )
        db.session.add(recordatorio)
        db.session.commit()

        if exitoso:
            flash('Recordatorio enviado por Telegram', 'success')
        else:
            flash('Error al enviar. Verifica TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en Railway.', 'danger')
    except Exception as e:
        flash(f'Error: {str(e)}', 'danger')

    return redirect(url_for('admin.clientes'))


@admin_bp.route('/mensajes/nuevo', methods=['GET', 'POST'])
@login_required
@admin_required
def nuevo_mensaje():
    from services.mensajeria import crear_mensaje
    from services.sanitizer import sanitize_html
    if request.method == 'POST':
        id_cliente = int(request.form.get('id_cliente'))
        asunto = request.form.get('asunto', '').strip()
        cuerpo = request.form.get('cuerpo', '').strip()
        cliente = Cliente.query.get_or_404(id_cliente)
        if not asunto:
            flash('El asunto es obligatorio', 'error')
            return redirect(url_for('admin.nuevo_mensaje'))
        crear_mensaje(cliente.id_cliente, asunto, sanitize_html(cuerpo) or '<p></p>',
                      es_automatico=False)
        db.session.commit()
        flash(f'Mensaje enviado a {cliente.nombre_completo}', 'success')
        return redirect(url_for('admin.mensajes'))
    clientes = Cliente.query.order_by(Cliente.numero_registro).all()
    return render_template('admin/nuevo_mensaje.html', clientes=clientes)


@admin_bp.route('/mensajes')
@login_required
@admin_required
def mensajes():
    msgs = Mensaje.query.order_by(Mensaje.creado_en.desc()).limit(200).all()
    return render_template('admin/mensajes.html', mensajes=msgs)


@admin_bp.route('/mensajes/<int:id_mensaje>/imagen')
@login_required
@admin_required
def archivo_mensaje(id_mensaje):
    m = Mensaje.query.get_or_404(id_mensaje)
    if not m.imagen_data:
        return ('', 404)
    return Response(m.imagen_data, mimetype=m.imagen_mime or 'image/jpeg')


@admin_bp.route('/solicitudes')
@login_required
@admin_required
def solicitudes():
    pendientes = SolicitudValidacion.query.filter_by(estado='pendiente')\
        .order_by(SolicitudValidacion.creado_en.desc()).all()
    aprobadas = SolicitudValidacion.query.filter_by(estado='aprobado')\
        .order_by(SolicitudValidacion.creado_en.desc()).all()
    rechazadas = SolicitudValidacion.query.filter_by(estado='rechazado')\
        .order_by(SolicitudValidacion.creado_en.desc()).all()
    return render_template('admin/solicitudes.html',
                           pendientes=pendientes, aprobadas=aprobadas,
                           rechazadas=rechazadas)


@admin_bp.route('/solicitudes/<int:id_solicitud>/archivo')
@login_required
@admin_required
def solicitud_archivo(id_solicitud):
    s = SolicitudValidacion.query.get_or_404(id_solicitud)
    try:
        ctx = json.loads(s.contexto or '{}')
    except (ValueError, TypeError):
        ctx = {}
    blob = ctx.get('data')
    mime = ctx.get('mime', 'application/octet-stream')
    if not blob:
        return ('', 404)
    try:
        raw = base64.b64decode(blob)
    except Exception:
        return ('', 404)
    return Response(raw, mimetype=mime)


@admin_bp.route('/solicitudes/<int:id_solicitud>/aprobar', methods=['POST'])
@login_required
@admin_required
def aprobar_solicitud(id_solicitud):
    s = SolicitudValidacion.query.get_or_404(id_solicitud)
    if s.estado != 'pendiente':
        flash('La solicitud ya fue resuelta', 'error')
        return redirect(url_for('admin.solicitudes'))
    try:
        ctx = json.loads(s.contexto or '{}')
    except (ValueError, TypeError):
        ctx = {}
    if s.tipo == 'foto':
        raw = base64.b64decode(ctx.get('data', '')) if ctx.get('data') else None
        if not raw:
            flash('La solicitud no tiene imagen válida', 'error')
            return redirect(url_for('admin.solicitudes'))
        s.cliente.foto_data = raw
        s.cliente.foto_mime = ctx.get('mime', 'image/jpeg')
        s.cliente.foto_url = None
        crear_mensaje(s.id_cliente, 'Foto aprobada', '¡Tu foto fue aprobada ✅ Ya está actualizada en tu perfil!', es_automatico=True)
        flash(f'Foto de {s.cliente.nombre_completo} aprobada', 'success')
    elif s.tipo == 'pago':
        fecha_pago = local_now().date()
        base = s.cliente.fecha_fin_membresia if s.cliente.fecha_fin_membresia and s.cliente.fecha_fin_membresia > fecha_pago else fecha_pago
        nuevo_fin = base + timedelta(days=30)
        s.cliente.fecha_inicio_membresia = fecha_pago
        s.cliente.fecha_fin_membresia = nuevo_fin
        monto_val = max(0.0, _parse_float(ctx.get('monto', 0)))
        db.session.add(Pago(
            id_cliente=s.id_cliente,
            monto=monto_val,
            fecha_pago=fecha_pago,
            metodo_pago='Comprobante',
            concepto='Renovación de membresía (portal)',
        ))
        crear_mensaje(s.id_cliente, 'Pago aprobado',
                      f'Tu pago fue aprobado ✅ Tu membresía vence el {nuevo_fin.strftime("%d/%m/%Y")}.', es_automatico=True)
        flash(f'Pago de {s.cliente.nombre_completo} aprobado. Membresía vence {nuevo_fin.strftime("%d/%m/%Y")}', 'success')
    else:
        flash(f'Tipo de solicitud no soportado: {s.tipo}', 'error')
        return redirect(url_for('admin.solicitudes'))
    s.estado = 'aprobado'
    s.resuelto_en = datetime.now()
    db.session.commit()
    return redirect(url_for('admin.solicitudes'))


@admin_bp.route('/solicitudes/<int:id_solicitud>/rechazar', methods=['POST'])
@login_required
@admin_required
def rechazar_solicitud(id_solicitud):
    s = SolicitudValidacion.query.get_or_404(id_solicitud)
    if s.estado != 'pendiente':
        flash('La solicitud ya fue resuelta', 'error')
        return redirect(url_for('admin.solicitudes'))
    comentario = request.form.get('comentario', '').strip()
    s.comentario_admin = comentario or None
    s.estado = 'rechazado'
    s.resuelto_en = datetime.now()
    etiqueta = 'Foto' if s.tipo == 'foto' else ('Pago' if s.tipo == 'pago' else s.tipo)
    cuerpo = f'Tu {etiqueta.lower()} fue rechazada.'
    if comentario:
        cuerpo += f' Motivo: {comentario}'
    crear_mensaje(s.id_cliente, f'{etiqueta} rechazada', cuerpo, es_automatico=True)
    db.session.commit()
    flash(f'{etiqueta} de {s.cliente.nombre_completo} rechazada', 'warning')
    return redirect(url_for('admin.solicitudes'))


def _validar_admin(nombre, email, password, secciones, admin_id):
    errores = []
    if not nombre:
        errores.append('El nombre es obligatorio')
    if not email:
        errores.append('El email es obligatorio')
    else:
        existente = Admin.query.filter_by(email=email).first()
        if existente and existente.id_admin != admin_id:
            errores.append('Ya existe un administrador con ese email')
    if admin_id is None and not password:
        errores.append('La contraseña es obligatoria')
    if not secciones:
        errores.append('Debes seleccionar al menos una sección')
    validas = set(SECCION_KEYS)
    if any(s not in validas for s in secciones):
        errores.append('Sección inválida')
    return errores


@admin_bp.route('/administradores')
@login_required
@admin_required
def administradores():
    admins = Admin.query.order_by(Admin.created_at.desc()).all()
    labels = {s['key']: s['label'] for s in SECCIONES}
    return render_template('admin/administradores.html', admins=admins, labels=labels)


@admin_bp.route('/administradores/nuevo', methods=['GET', 'POST'])
@login_required
@admin_required
def nuevo_administrador():
    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        secciones = request.form.getlist('secciones')
        activo = request.form.get('activo') == 'on'

        errores = _validar_admin(nombre, email, password, secciones, None)
        if errores:
            for e in errores:
                flash(e, 'error')
            return render_template('admin/administrador_form.html', admin=None,
                                   secciones_marcadas=secciones, SECCIONES=SECCIONES)

        db.session.add(Admin(nombre=nombre, email=email,
                             password_hash=generate_password_hash(password),
                             rol='admin', activo=activo, permisos=','.join(secciones)))
        db.session.commit()
        flash('Administrador creado exitosamente', 'success')
        return redirect(url_for('admin.administradores'))

    return render_template('admin/administrador_form.html', admin=None,
                           secciones_marcadas=[], SECCIONES=SECCIONES)


@admin_bp.route('/administradores/<int:id_admin>/editar', methods=['GET', 'POST'])
@login_required
@admin_required
def editar_administrador(id_admin):
    admin_obj = Admin.query.get_or_404(id_admin)
    if admin_obj.rol == 'superadmin':
        flash('La cuenta super admin no se puede editar', 'error')
        return redirect(url_for('admin.administradores'))

    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        secciones = request.form.getlist('secciones')
        activo = request.form.get('activo') == 'on'

        errores = _validar_admin(nombre, email, password, secciones, admin_obj.id_admin)
        if errores:
            for e in errores:
                flash(e, 'error')
            return render_template('admin/administrador_form.html', admin=admin_obj,
                                   secciones_marcadas=secciones, SECCIONES=SECCIONES)

        admin_obj.nombre = nombre
        admin_obj.email = email
        admin_obj.permisos = ','.join(secciones)
        admin_obj.activo = activo
        if password:
            admin_obj.password_hash = generate_password_hash(password)
        db.session.commit()
        flash('Administrador actualizado', 'success')
        return redirect(url_for('admin.administradores'))

    marcadas = [s.strip() for s in (admin_obj.permisos or '').split(',') if s.strip()]
    return render_template('admin/administrador_form.html', admin=admin_obj,
                           secciones_marcadas=marcadas, SECCIONES=SECCIONES)


@admin_bp.route('/administradores/<int:id_admin>/activar', methods=['POST'])
@login_required
@admin_required
def activar_administrador(id_admin):
    admin_obj = Admin.query.get_or_404(id_admin)
    if admin_obj.rol == 'superadmin':
        flash('La cuenta super admin no se puede modificar', 'error')
        return redirect(url_for('admin.administradores'))
    admin_obj.activo = True
    db.session.commit()
    flash('Administrador activado', 'success')
    return redirect(url_for('admin.administradores'))


@admin_bp.route('/administradores/<int:id_admin>/desactivar', methods=['POST'])
@login_required
@admin_required
def desactivar_administrador(id_admin):
    admin_obj = Admin.query.get_or_404(id_admin)
    if admin_obj.rol == 'superadmin':
        flash('La cuenta super admin no se puede modificar', 'error')
        return redirect(url_for('admin.administradores'))
    if admin_obj.id_admin == current_user.id_admin:
        flash('No puedes desactivar tu propia cuenta', 'error')
        return redirect(url_for('admin.administradores'))
    admin_obj.activo = False
    db.session.commit()
    flash('Administrador desactivado', 'success')
    return redirect(url_for('admin.administradores'))


@admin_bp.route('/administradores/<int:id_admin>/reset-password', methods=['POST'])
@login_required
@admin_required
def reset_password_administrador(id_admin):
    admin_obj = Admin.query.get_or_404(id_admin)
    if admin_obj.rol == 'superadmin':
        flash('La cuenta super admin no se puede modificar', 'error')
        return redirect(url_for('admin.administradores'))
    password = request.form.get('password', '')
    if not password:
        flash('La contraseña no puede estar vacía', 'error')
        return redirect(url_for('admin.administradores'))
    admin_obj.password_hash = generate_password_hash(password)
    db.session.commit()
    flash('Contraseña actualizada', 'success')
    return redirect(url_for('admin.administradores'))



