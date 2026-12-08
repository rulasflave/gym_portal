from flask import Response, redirect, url_for


def cliente_photo_response(cliente):
    """Return a Flask response serving a Cliente's stored or static photo."""
    if cliente.foto_data:
        return Response(cliente.foto_data, mimetype=cliente.foto_mime or 'image/jpeg')
    if cliente.foto_url:
        return redirect(url_for('static', filename='uploads/' + cliente.foto_url))
    return ('', 404)
