import pytest
from extensions import db
from models.admin import Admin
from werkzeug.security import generate_password_hash


def _login_admin(client, app, nombre='Test Admin', email='admin@test.com', rol='superadmin'):
    with app.app_context():
        from extensions import db
        from models.admin import Admin
        pw = generate_password_hash('test123')
        admin = Admin(nombre=nombre, email=email, password_hash=pw, rol=rol)
        db.session.add(admin)
        db.session.commit()
    client.post('/vitelas/login', data={'usuario': email, 'password': 'test123'})


def test_admin_dashboard_requires_admin_role(app, client):
    with app.app_context():
        password = generate_password_hash('test123')
        admin = Admin(
            nombre='Test Admin',
            email='admin@test.com',
            password_hash=password,
            rol='superadmin'
        )
        db.session.add(admin)
        db.session.commit()
        
        client.post('/vitelas/login', data={
            'usuario': 'admin@test.com',
            'password': 'test123'
        })
    
    response = client.get('/vitelas/admin/dashboard')
    assert response.status_code == 200

def test_admin_dashboard_uses_admin_shell(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/dashboard')
    assert resp.status_code == 200
    assert b'admin-sidebar' in resp.data
    assert b'id="adminMenuToggle"' in resp.data
    assert b'admin.css' in resp.data

def test_admin_dashboard_shows_stats(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/dashboard')
    assert b'Total Clientes' in resp.data
    assert b'admin-stats' in resp.data

def test_admin_clientes_lists_table(app, client):
    _login_admin(client, app)
    with app.app_context():
        from extensions import db
        from models.cliente import Cliente
        from werkzeug.security import generate_password_hash
        if not Cliente.query.first():
            cliente = Cliente(
                numero_registro='V001',
                nombre_completo='Cliente Test',
                usuario_login='cliente1',
                password_hash=generate_password_hash('test123'),
            )
            db.session.add(cliente)
            db.session.commit()
    resp = client.get('/vitelas/admin/clientes')
    assert b'admin-table' in resp.data
    assert b'admin-search' in resp.data

def test_admin_clientes_shows_apodo_y_dias_vencido(app, client):
    _login_admin(client, app)
    with app.app_context():
        from extensions import db
        from datetime import date, timedelta
        from models.cliente import Cliente
        from werkzeug.security import generate_password_hash
        if not Cliente.query.first():
            cliente = Cliente(
                numero_registro='V010',
                nombre_completo='Cliente Apodo',
                nickname='ElToro',
                usuario_login='apodo',
                password_hash=generate_password_hash('test123'),
                fecha_inicio_membresia=date.today() - timedelta(days=40),
                fecha_fin_membresia=date.today() - timedelta(days=6),
            )
            db.session.add(cliente)
            db.session.commit()
    resp = client.get('/vitelas/admin/clientes')
    assert b'Apodo' in resp.data
    assert b'ElToro' in resp.data
    assert b'd\xc3\xadas vencido' in resp.data

def test_admin_cliente_form_renders(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/clientes/nuevo')
    assert b'admin-form-grid' in resp.data
    assert b'nombre_completo' in resp.data
    assert b'horario' in resp.data

def test_admin_nuevo_cliente_guarda_horario(app, client):
    _login_admin(client, app)
    from models.cliente import Cliente
    from extensions import db
    r = client.post('/vitelas/admin/clientes/nuevo', data={
        'numero_registro': 'V090',
        'nombre_completo': 'Horario Test',
        'tipo_membresia': 'Normal',
        'horario': 'Matutino',
    })
    assert r.status_code in (302, 200)
    with app.app_context():
        c = Cliente.query.filter_by(numero_registro='V090').first()
        assert c is not None
        assert c.horario == 'Matutino'

def test_admin_editar_cliente_guarda_horario(app, client):
    _login_admin(client, app)
    from models.cliente import Cliente
    from werkzeug.security import generate_password_hash
    from extensions import db
    with app.app_context():
        c = Cliente(numero_registro='V091', nombre_completo='Edit Horario',
                    usuario_login='V091', password_hash=generate_password_hash('test123'))
        db.session.add(c)
        db.session.commit()
        cid = c.id_cliente
    r = client.post(f'/vitelas/admin/clientes/{cid}/editar', data={
        'nombre_completo': 'Edit Horario',
        'horario': 'Nocturno',
    })
    assert r.status_code in (302, 200)
    with app.app_context():
        c = db.session.get(Cliente, cid)
        assert c.horario == 'Nocturno'

def test_admin_cliente_qr_renders(app, client):
    _login_admin(client, app)
    from models.cliente import Cliente
    from werkzeug.security import generate_password_hash
    with app.app_context():
        from extensions import db
        if not Cliente.query.first():
            cl = Cliente(numero_registro='V002', nombre_completo='QR User',
                         usuario_login='qruser', password_hash=generate_password_hash('test123'))
            db.session.add(cl)
            db.session.commit()
        cl = Cliente.query.first()
    resp = client.get(f'/vitelas/admin/clientes/{cl.id_cliente}/qr')
    assert b'admin-qr-box' in resp.data
    assert b'qr-image' in resp.data

def test_admin_pagos_lists_table(app, client):
    _login_admin(client, app)
    with app.app_context():
        from extensions import db
        from models.cliente import Cliente
        from models.pago import Pago
        from werkzeug.security import generate_password_hash
        from datetime import date
        if not Pago.query.first():
            cliente = Cliente(numero_registro='V003', nombre_completo='Cliente Pago',
                              usuario_login='pago1', password_hash=generate_password_hash('test123'))
            db.session.add(cliente)
            db.session.commit()
            pago = Pago(id_cliente=cliente.id_cliente, monto=100.0,
                        fecha_pago=date.today(), concepto='Membresía', metodo_pago='Efectivo')
            db.session.add(pago)
            db.session.commit()
    resp = client.get('/vitelas/admin/pagos')
    assert b'admin-table' in resp.data

def test_admin_pago_form_renders(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/pagos/nuevo')
    assert b'admin-select' in resp.data
    assert b'metodo_pago' in resp.data

def test_admin_pago_form_cliente_select_searchable(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/pagos/nuevo')
    html = resp.data.decode()
    select = html[html.index('<select'):html.index('</select>')]
    assert 'data-searchable' in select
    assert 'id_cliente' in select

def test_admin_nuevo_mensaje_cliente_select_searchable(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/mensajes/nuevo')
    assert resp.status_code == 200
    html = resp.data.decode()
    select = html[html.index('<select'):html.index('</select>')]
    assert 'data-searchable' in select
    assert 'id_cliente' in select

def test_admin_noticias_lists_table(app, client):
    _login_admin(client, app)
    with app.app_context():
        from extensions import db
        from models.noticia import Noticia
        if not Noticia.query.first():
            noticia = Noticia(titulo='Noticia Test', contenido='Contenido de prueba')
            db.session.add(noticia)
            db.session.commit()
    resp = client.get('/vitelas/admin/noticias')
    assert b'admin-table' in resp.data

def test_admin_noticia_form_renders(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/noticias/nueva')
    assert b'admin-textarea' in resp.data
    assert b'contenido' in resp.data

def test_admin_reportes_renders(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/reportes')
    assert b'admin-table' in resp.data
    assert b'Reporte de Clientes' in resp.data
    assert b'Reporte de Pagos' in resp.data

def test_admin_configuracion_renders(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/configuracion-recordatorios')
    assert b'dias_antes' in resp.data
    assert b'admin-textarea' in resp.data

def test_clientes_has_pagination_controls(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/clientes')
    assert b'admin-search' in resp.data
    assert b'id="adminTableBody"' in resp.data
    assert b'data-total' in resp.data

def test_clientes_search_ajax(app, client):
    _login_admin(client, app)
    with app.app_context():
        from models.cliente import Cliente
        from werkzeug.security import generate_password_hash
        for i in range(1, 26):
            c = Cliente(
                numero_registro=f'V{i:03d}',
                nombre_completo=f'Cliente {i}',
                nickname='ElToro' if i == 1 else None,
                telefono=f'555000{i:03d}',
                usuario_login=f'v{i}',
                password_hash=generate_password_hash('x'),
            )
            db.session.add(c)
        db.session.commit()
    resp = client.get('/vitelas/admin/clientes?q=V002', headers={'X-Requested-With': 'XMLHttpRequest'})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['total'] == 1
    assert data['total_pages'] == 1
    assert b'V002' in data['html'].encode()
    assert b'V001' not in data['html'].encode()

def test_clientes_pagination_ajax(app, client):
    _login_admin(client, app)
    with app.app_context():
        from models.cliente import Cliente
        from werkzeug.security import generate_password_hash
        for i in range(1, 26):
            c = Cliente(
                numero_registro=f'V{i:03d}',
                nombre_completo=f'Cliente {i}',
                usuario_login=f'v{i}',
                password_hash=generate_password_hash('x'),
            )
            db.session.add(c)
        db.session.commit()
    resp = client.get('/vitelas/admin/clientes?page=2', headers={'X-Requested-With': 'XMLHttpRequest'})
    data = resp.get_json()
    assert data['total'] == 25
    assert data['total_pages'] == 2   # 25/20 -> ceil = 2
    assert data['page'] == 2
    # Página 2 en PER_PAGE=20: filas 21-25 (V021..V025)
    assert b'V021' in data['html'].encode()
    assert b'V011' not in data['html'].encode()

def test_pagos_has_search_and_pagination(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/pagos')
    assert b'admin-search' in resp.data
    assert b'adminTableBody' in resp.data
    assert b'data-total' in resp.data

def test_pagos_search_ajax(app, client):
    _login_admin(client, app)
    from models.cliente import Cliente
    from models.pago import Pago
    from werkzeug.security import generate_password_hash
    from datetime import date, timedelta
    with app.app_context():
        c = Cliente(
            numero_registro='V001', nombre_completo='Cliente Uno',
            usuario_login='v1', password_hash=generate_password_hash('x'))
        db.session.add(c)
        db.session.flush()
        db.session.add(Pago(id_cliente=c.id_cliente, monto=100, fecha_pago=date.today(),
                            concepto='Mensualidad octubre', metodo_pago='Efectivo'))
        db.session.commit()
    resp = client.get('/vitelas/admin/pagos?q=Mensualidad octubre', headers={'X-Requested-With': 'XMLHttpRequest'})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['total'] == 1
    assert b'Mensualidad octubre' in data['html'].encode()

def test_noticias_has_search_and_pagination(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/noticias')
    assert b'admin-search' in resp.data
    assert b'adminTableBody' in resp.data

def test_noticias_search_ajax(app, client):
    _login_admin(client, app)
    from models.noticia import Noticia
    with app.app_context():
        db.session.add(Noticia(titulo='Promo navideña', contenido='50% de descuento'))
        db.session.add(Noticia(titulo='Cierre por mantenimiento', contenido='Reapertura pronto'))
        db.session.commit()
    resp = client.get('/vitelas/admin/noticias?q=navide', headers={'X-Requested-With': 'XMLHttpRequest'})
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['total'] == 1
    assert b'Promo navide' in data['html'].encode()


def test_config_recordatorios_saves_chat_ids(app, client):
    _login_admin(client, app)
    resp = client.post('/vitelas/admin/configuracion-recordatorios', data={
        'dias_antes': '3', 'horario_envio': '09:00', 'activo': 'on',
        'mensaje_recordatorio': 'Hola {nombre}', 'chat_ids': '111,222'
    })
    assert resp.status_code == 302
    with app.app_context():
        from models.configuracion_recordatorio import ConfiguracionRecordatorio
        cfg = ConfiguracionRecordatorio.get_config()
        assert cfg.chat_ids == '111,222'

def test_config_recordatorios_form_shows_chat_ids_field(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/configuracion-recordatorios')
    assert b'Chat IDs' in resp.data

def test_reportes_table(app, client):
    _login_admin(client, app)
    resp = client.get('/vitelas/admin/reportes')
    assert b'admin-table' in resp.data
    assert b'Reporte de Clientes' in resp.data
    assert b'Reporte de Pagos' in resp.data
    assert b'reporte_clientes_pdf' in resp.data or b'clientes/pdf' in resp.data
    assert b'reporte_pagos_excel' in resp.data or b'pagos/excel' in resp.data


def test_admin_bloqueado_en_portales_cliente(app, client):
    _login_admin(client, app)
    assert client.get('/vitelas/portal/dashboard').status_code == 404
    assert client.get('/ax/portal/dashboard').status_code == 404


def test_nuevo_cliente_sugiere_registro_axis_con_continuidad(app, client):
    from models.cliente import Cliente
    _login_admin(client, app)
    with app.app_context():
        db.session.add(Cliente(
            numero_registro='A001', nombre_completo='Axis Uno',
            usuario_login='A001', password_hash=generate_password_hash('test123'),
            empresa='Axis'))
        db.session.commit()
    body = client.get('/vitelas/admin/clientes/nuevo').data.decode()
    assert 'A002' in body
    assert 'V001' in body


def test_nuevo_cliente_sugiere_registro_v_con_continuidad(app, client):
    from models.cliente import Cliente
    _login_admin(client, app)
    with app.app_context():
        db.session.add(Cliente(
            numero_registro='V002', nombre_completo='Box Dos',
            usuario_login='V002', password_hash=generate_password_hash('test123'),
            empresa='Box'))
        db.session.commit()
    body = client.get('/vitelas/admin/clientes/nuevo').data.decode()
    assert 'V003' in body
    assert 'A001' in body


def test_noticia_imagen_persiste_en_bd(app, client):
    import io
    from PIL import Image
    from models.noticia import Noticia
    _login_admin(client, app)
    buf = io.BytesIO()
    Image.new('RGB', (400, 300), (10, 80, 160)).save(buf, format='PNG')
    buf.seek(0)
    resp = client.post('/vitelas/admin/noticias/nueva', data={
        'titulo': 'Noticia BD',
        'contenido': 'Con imagen persistente',
        'activa': 'on',
        'imagen_file': (buf, 'banner.png'),
    }, content_type='multipart/form-data', follow_redirects=True)
    assert resp.status_code == 200
    with app.app_context():
        n = Noticia.query.filter_by(titulo='Noticia BD').one()
        assert n.imagen_data is not None
        assert n.imagen_url.endswith(f'/vitelas/admin/noticias/{n.id_noticia}/imagen')
        url = n.imagen_url
    assert client.get(url).status_code == 200


def test_home_imagenes_no_dan_404(client):
    import re
    html = client.get('/').get_data(as_text=True)
    css = client.get('/static/css/home.css').get_data(as_text=True)
    paths = set(re.findall(r'/static/[^\s"\'\)]+\.(?:jpg|jpeg|png|webp|svg)', html + '\n' + css))
    assert paths
    for p in paths:
        assert client.get(p).status_code == 200, p
    assert client.get('/favicon.ico').status_code in (200, 302)
