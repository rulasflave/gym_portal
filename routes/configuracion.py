from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_required
from models.configuracion_recordatorio import ConfiguracionRecordatorio
from services.permisos import requiere_seccion
from extensions import db

config_bp = Blueprint('configuracion', __name__)


@config_bp.route('/admin/configuracion-recordatorios', methods=['GET', 'POST'])
@login_required
@requiere_seccion('recordatorios')
def configuracion_recordatorios():
    config = ConfiguracionRecordatorio.get_config()

    if request.method == 'POST':
        try:
            dias = max(0, int(request.form.get('dias_antes', 3)))
        except (ValueError, TypeError):
            dias = 3
        horario = (request.form.get('horario_envio', '09:00') or '09:00').strip()
        try:
            hh, mm = map(int, horario.split(':'))
            if not (0 <= hh <= 23 and 0 <= mm <= 59):
                horario = '09:00'
            else:
                horario = f'{hh:02d}:{mm:02d}'
        except (ValueError, TypeError):
            horario = '09:00'

        config.dias_antes = dias
        config.horario_envio = horario
        config.activo = request.form.get('activo') == 'on'
        config.mensaje_recordatorio = request.form.get('mensaje_recordatorio', '')
        config.chat_ids = request.form.get('chat_ids', '').strip()

        db.session.commit()
        flash('Configuración actualizada exitosamente', 'success')
        return redirect(url_for('configuracion.configuracion_recordatorios'))

    return render_template('admin/configuracion_recordatorios.html', config=config)
