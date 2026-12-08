from datetime import timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from models.cliente import Cliente
from models.configuracion_recordatorio import ConfiguracionRecordatorio
from models.recordatorio_enviado import RecordatorioEnviado
from services.notification_service import send_telegram
from services.timeutil import TZ_LOCAL, local_now
from extensions import db

scheduler = BackgroundScheduler(timezone=TZ_LOCAL)


def send_reminders():
    with scheduler.app.app_context():
        config = ConfiguracionRecordatorio.get_config()

        if not config.activo:
            return

        target_date = local_now().date() + timedelta(days=config.dias_antes)

        clientes = Cliente.query.filter(
            Cliente.fecha_fin_membresia == target_date,
            Cliente.activo == True
        ).all()

        for cliente in clientes:
            mensaje = config.mensaje_recordatorio.format(
                nombre=cliente.nickname or cliente.nombre_completo,
                tipo=cliente.tipo_membresia or 'General',
                días=config.dias_antes,
                fecha=cliente.fecha_fin_membresia.strftime('%d/%m/%Y')
            )

            exitoso = send_telegram(mensaje)

            recordatorio = RecordatorioEnviado(
                id_cliente=cliente.id_cliente,
                tipo='automatico',
                mensaje=mensaje,
                exitoso=exitoso
            )
            db.session.add(recordatorio)

        db.session.commit()


def _parse_horario(horario):
    try:
        hora, minuto = map(int, (horario or '').split(':'))
        if 0 <= hora <= 23 and 0 <= minuto <= 59:
            return hora, minuto
    except (ValueError, TypeError, AttributeError):
        pass
    return 9, 0


def init_scheduler(app):
    scheduler.app = app

    with app.app_context():
        try:
            config = ConfiguracionRecordatorio.get_config()
            horario = config.horario_envio
        except Exception:
            horario = '09:00'

        hora, minuto = _parse_horario(horario)

        scheduler.add_job(
            send_reminders, 'cron', hour=hora, minute=minuto,
            id='send_reminders', replace_existing=True,
        )
        if not scheduler.running:
            scheduler.start()
