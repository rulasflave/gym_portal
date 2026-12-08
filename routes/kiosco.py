from flask import Blueprint, render_template, request, jsonify, url_for
from models.cliente import Cliente
from models.asistencia import Asistencia
from extensions import db
from datetime import datetime, timezone
from services.timeutil import local_now, to_local
from services.foto_service import cliente_photo_response

kiosco_bp = Blueprint('kiosco', __name__)


def _hora_local(dt):
    if dt is None:
        return '--:--'
    return to_local(dt).strftime('%H:%M')

@kiosco_bp.route('/')
def scanner():
    return render_template('kiosco/scanner.html')

@kiosco_bp.route('/foto/<int:id_cliente>')
def foto_cliente(id_cliente):
    cliente = Cliente.query.get_or_404(id_cliente)
    return cliente_photo_response(cliente)


@kiosco_bp.route('/ultimos-accesos')
def ultimos_accesos():
    asistencias = (Asistencia.query
                   .order_by(Asistencia.fecha_hora_entrada.desc())
                   .limit(5)
                   .all())
    accesos = []
    for a in asistencias:
        cliente = a.cliente
        if not cliente:
            continue
        accesos.append({
            'nombre': cliente.nickname or cliente.nombre_completo,
            'hora': _hora_local(a.fecha_hora_entrada),
            'foto_url': url_for('kiosco.foto_cliente', id_cliente=cliente.id_cliente) if (cliente.foto_data or cliente.foto_url) else None
        })
    return jsonify(accesos)

@kiosco_bp.route('/validar', methods=['POST'])
def validar_codigo():
    payload = request.get_json(silent=True) or {}
    codigo = str(payload.get('codigo', '')).strip().upper()
    if not codigo:
        return jsonify({
            'status': 'error',
            'message': 'Código no válido. Consulta en recepción.'
        })

    cliente = Cliente.query.filter_by(numero_registro=codigo).first()

    if not cliente:
        return jsonify({
            'status': 'error',
            'message': 'Código no válido. Consulta en recepción.'
        })

    hoy = local_now().date()
    foto_url = url_for('kiosco.foto_cliente', id_cliente=cliente.id_cliente) if (cliente.foto_data or cliente.foto_url) else None

    if not cliente.is_membresia_activa:
        # Check if within 2-day grace period (only for expired memberships)
        if cliente.fecha_fin_membresia and cliente.estado_membresia == 'vencida':
            dias_expirado = (hoy - cliente.fecha_fin_membresia).days
            if 1 <= dias_expirado <= 2:
                asistencia = Asistencia(
                    id_cliente=cliente.id_cliente,
                    fecha_hora_entrada=datetime.now(timezone.utc),
                    qr_escaneado=True
                )
                db.session.add(asistencia)
                db.session.commit()

                return jsonify({
                    'status': 'ok',
                    'grace_period': True,
                    'dias_expirado': dias_expirado,
                    'nombre': cliente.nickname or cliente.nombre_completo,
                    'nombre_completo': cliente.nombre_completo,
                    'numero_registro': cliente.numero_registro,
                    'foto_url': foto_url,
                    'tipo_membresia': cliente.tipo_membresia,
                    'fecha_fin': cliente.fecha_fin_membresia.strftime('%d/%m/%Y'),
                    'es_cumpleanos': False,
                    'alerta_vencimiento': False,
                    'dias_restantes': None,
                    'mensaje': f'⚠️ Días de gracia: {dias_expirado}/2. ¡Renueva ya!'
                })

        if cliente.fecha_fin_membresia and cliente.estado_membresia == 'vencida':
            msg_inactiva = f'Tu membresía venció el {cliente.fecha_fin_membresia.strftime("%d/%m/%Y")}. Renueva para continuar.'
        elif cliente.estado_membresia == 'pendiente' and cliente.fecha_inicio_membresia:
            msg_inactiva = f'Tu membresía inicia el {cliente.fecha_inicio_membresia.strftime("%d/%m/%Y")}.'
        else:
            msg_inactiva = 'Tu membresía no tiene vigencia activa. Consulta en recepción.'

        return jsonify({
            'status': 'vencida',
            'message': msg_inactiva,
            'nombre': cliente.nickname or cliente.nombre_completo
        })

    asistencia = Asistencia(
        id_cliente=cliente.id_cliente,
        fecha_hora_entrada=datetime.now(timezone.utc),
        qr_escaneado=True
    )
    db.session.add(asistencia)
    db.session.commit()

    es_cumple = False
    if cliente.fecha_nacimiento:
        es_cumple = cliente.fecha_nacimiento.month == hoy.month and cliente.fecha_nacimiento.day == hoy.day

    dias_restantes = None
    alerta_vencimiento = False
    if cliente.fecha_fin_membresia:
        delta = cliente.fecha_fin_membresia - hoy
        dias_restantes = delta.days
        if dias_restantes <= 3:
            alerta_vencimiento = True

    return jsonify({
        'status': 'ok',
        'grace_period': False,
        'nombre': cliente.nickname or cliente.nombre_completo,
        'nombre_completo': cliente.nombre_completo,
        'numero_registro': cliente.numero_registro,
        'foto_url': foto_url,
        'tipo_membresia': cliente.tipo_membresia,
        'fecha_fin': cliente.fecha_fin_membresia.strftime('%d/%m/%Y') if cliente.fecha_fin_membresia else None,
        'es_cumpleanos': es_cumple,
        'alerta_vencimiento': alerta_vencimiento,
        'dias_restantes': dias_restantes,
        'mensaje': f'¡Feliz cumpleaños {cliente.nickname or cliente.nombre_completo}! 🎂🎉' if es_cumple else f'Bienvenido {cliente.nickname or cliente.nombre_completo}!'
    })
