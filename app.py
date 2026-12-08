from flask import Flask, redirect, url_for
from config import Config
from extensions import db, login_manager

def migrate_config_column(app):
    with app.app_context():
        try:
            db.create_all()
        except Exception as e:
            print(f"create_all: {e}")
        try:
            result = db.session.execute(db.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='configuracion_recordatorio' AND column_name='mensaje_whatsapp'"
            ))
            if result.fetchone():
                db.session.execute(db.text(
                    "ALTER TABLE configuracion_recordatorio RENAME COLUMN mensaje_whatsapp TO mensaje_recordatorio"
                ))
                db.session.commit()
                print("Migrated: renamed mensaje_whatsapp to mensaje_recordatorio")
            else:
                print("No migration needed")
        except Exception as e:
            print(f"Migration skip: {e}")
            try:
                db.session.rollback()
            except Exception:
                pass
        try:
            result = db.session.execute(db.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='clientes' AND column_name='empresa'"
            ))
            if not result.fetchone():
                db.session.execute(db.text(
                    "ALTER TABLE clientes ADD COLUMN empresa VARCHAR(20)"
                ))
                db.session.commit()
                print("Migrated: added empresa column to clientes")
        except Exception as e:
            print(f"Migration empresa skip: {e}")
            try:
                db.session.rollback()
            except Exception:
                pass
        try:
            result = db.session.execute(db.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='clientes' AND column_name='foto_data'"
            ))
            if not result.fetchone():
                db.session.execute(db.text(
                    "ALTER TABLE clientes ADD COLUMN foto_data BYTEA"
                ))
                db.session.execute(db.text(
                    "ALTER TABLE clientes ADD COLUMN foto_mime VARCHAR(50)"
                ))
                db.session.commit()
                print("Migrated: added foto_data and foto_mime columns to clientes")
        except Exception as e:
            print(f"Migration foto skip: {e}")
            try:
                db.session.rollback()
            except Exception:
                pass
        try:
            result = db.session.execute(db.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='configuracion_recordatorio' AND column_name='chat_ids'"
            ))
            if not result.fetchone():
                db.session.execute(db.text(
                    "ALTER TABLE configuracion_recordatorio ADD COLUMN chat_ids TEXT"
                ))
                db.session.commit()
                print("Migrated: added chat_ids column to configuracion_recordatorio")
        except Exception as e:
            print(f"Migration chat_ids skip: {e}")
            try:
                db.session.rollback()
            except Exception:
                pass
        try:
            result = db.session.execute(db.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name='clientes' AND column_name='horario'"
            ))
            if not result.fetchone():
                db.session.execute(db.text(
                    "ALTER TABLE clientes ADD COLUMN horario VARCHAR(20)"
                ))
                db.session.commit()
                print("Migrated: added horario column to clientes")
        except Exception as e:
            print(f"Migration horario skip: {e}")
            try:
                db.session.rollback()
            except Exception:
                pass
        try:
            def ensure_columns(table, cols):
                existing = {row[0] for row in db.session.execute(
                    db.text(
                        "SELECT column_name FROM information_schema.columns "
                        "WHERE table_name=:t"
                    ), {'t': table})}
                for name, ctype in cols:
                    if name not in existing:
                        db.session.execute(db.text(
                            f"ALTER TABLE {table} ADD COLUMN {name} {ctype}"
                        ))
                db.session.commit()
                print(f"Migrated: ensured {len(cols)} columns on {table}")

            ensure_columns('clientes', [
                ('wod_grace', 'VARCHAR(50)'), ('wod_filthy50', 'VARCHAR(50)'),
                ('wod_fight_gone_bad', 'VARCHAR(50)'), ('wod_murph', 'VARCHAR(50)'),
                ('wod_max_pull_ups', 'VARCHAR(50)'), ('wod_fran', 'VARCHAR(50)'),
                ('wod_sprint_400m', 'VARCHAR(50)'), ('wod_helen', 'VARCHAR(50)'),
                ('wod_run_5km', 'VARCHAR(50)'), ('lift_clean_jerk', 'VARCHAR(50)'),
                ('lift_snatch', 'VARCHAR(50)'), ('lift_deadlift', 'VARCHAR(50)'),
                ('lift_back_squat', 'VARCHAR(50)'), ('lift_bench_press', 'VARCHAR(50)'),
                ('lift_overhead_squat', 'VARCHAR(50)'), ('atleta_box', 'VARCHAR(50)'),
                ('atleta_peso', 'VARCHAR(50)'), ('atleta_estatura', 'VARCHAR(50)'),
                ('atleta_talla_playera', 'VARCHAR(50)'), ('atleta_tipo_sangre', 'VARCHAR(50)'),
            ])

            ensure_columns('admins', [('permisos', 'TEXT')])
            ensure_columns('noticias', [('imagen_data', 'BYTEA'), ('imagen_mime', 'VARCHAR(50)')])
        except Exception as e:
            print(f"Migration entrenamiento skip: {e}")
            try:
                db.session.rollback()
            except Exception:
                pass

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    
    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'

    @login_manager.user_loader
    def load_user(user_id):
        from models.cliente import Cliente
        from models.admin import Admin
        if user_id.startswith('cliente-'):
            return Cliente.query.get(int(user_id.split('-', 1)[1]))
        if user_id.startswith('admin-'):
            return Admin.query.get(int(user_id.split('-', 1)[1]))
        return None

    from routes.auth import auth_bp
    app.register_blueprint(auth_bp, url_prefix='/vitelas')

    from routes.cliente_portal import cliente_bp
    from routes.admin_portal import admin_bp
    app.register_blueprint(cliente_bp, url_prefix='/vitelas/portal')
    app.register_blueprint(admin_bp, url_prefix='/vitelas/admin')

    from routes.axis_portal import axis_bp
    app.register_blueprint(axis_bp, url_prefix='/ax/portal')

    from routes.ax_auth import ax_auth_bp
    app.register_blueprint(ax_auth_bp, url_prefix='/ax')

    from routes.kiosco import kiosco_bp
    app.register_blueprint(kiosco_bp, url_prefix='/vitelas/kiosco')

    from routes.configuracion import config_bp
    app.register_blueprint(config_bp, url_prefix='/vitelas')

    from routes.vitelas_public import vitelas_public_bp
    app.register_blueprint(vitelas_public_bp, url_prefix='/vitelas')

    from routes.ax_public import ax_public_bp
    app.register_blueprint(ax_public_bp, url_prefix='/ax')

    from services.timeutil import to_local
    app.jinja_env.filters['localdt'] = lambda dt, fmt: to_local(dt).strftime(fmt) if dt is not None else '—'

    from services.permisos import SECCIONES, secciones_de, es_super
    app.jinja_env.globals['SECCIONES'] = SECCIONES
    app.jinja_env.globals['secciones_de'] = secciones_de
    app.jinja_env.globals['es_super'] = es_super

    @app.context_processor
    def inject_mensajes():
        from flask_login import current_user
        from services.mensajeria import no_leidos
        from models.mensaje import Mensaje
        if not hasattr(current_user, 'is_authenticated') or not current_user.is_authenticated:
            return {}
        if getattr(current_user, '__class__', None).__name__ != 'Cliente':
            return {}
        cid = int(current_user.get_id().split('-', 1)[1])
        from models.cliente import Cliente
        cliente = db.session.get(Cliente, cid)
        if cliente is None:
            return {}
        recientes = Mensaje.query.filter_by(id_cliente=cid)\
            .order_by(Mensaje.creado_en.desc()).limit(5).all()
        return {
            'mensajes_no_leidos': no_leidos(cid),
            'mensajes_recientes': recientes,
        }

    @app.context_processor
    def inject_brand():
        from flask_login import current_user
        from services.branding import get_brand
        if not hasattr(current_user, 'is_authenticated') or not current_user.is_authenticated:
            return {'brand': None}
        if getattr(current_user, '__class__', None).__name__ != 'Cliente':
            return {'brand': None}
        return {'brand': get_brand(current_user.empresa)}

    @app.context_processor
    def inject_solicitudes_pendientes():
        from flask_login import current_user
        from models.solicitud_validacion import SolicitudValidacion
        if not hasattr(current_user, 'is_authenticated') or not current_user.is_authenticated:
            return {'solicitudes_pendientes': 0}
        if getattr(current_user, '__class__', None).__name__ != 'Admin':
            return {'solicitudes_pendientes': 0}
        return {'solicitudes_pendientes': SolicitudValidacion.query.filter_by(estado='pendiente').count()}

    migrate_config_column(app)

    try:
        from services.reminder_scheduler import init_scheduler
        init_scheduler(app)
    except Exception as e:
        print(f"Scheduler init error: {e}")

    from flask import render_template

    @app.route('/')
    def index():
        return render_template('home/index.html')

    @app.route('/favicon.ico')
    def favicon():
        return redirect(url_for('static', filename='ax/assets/images/axis-isotipo.svg'))

    @app.cli.command("init-db")
    def init_db_command():
        db.create_all()
        print("Initialized the database.")

    @app.cli.command("seed-db")
    def seed_db_command():
        from seed_data import seed_database
        seed_database()

    return app

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True)
