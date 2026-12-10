#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""Submit text, images and PDFs and browse personal or administrative history."""
##################################
# Import External packages
##################################
import os
import secrets
from datetime import datetime, timezone

# Flask
from flask import Blueprint, Request, abort, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required
from werkzeug.wsgi import get_input_stream

##################################
# Import Project packages
##################################
from Role_Manager import login_user_no_api, no_cache
from lib import submissions

# ============ VARIABLES ============
PasteSubmit = Blueprint('PasteSubmit', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/submit'))


# ============ Validators ============
def _set_upload_limits():
    # Allow for multipart headers and UTF-8 form encoding before parsing the form.
    limit = max(submissions.TEXT_LIMIT * 3, submissions.PDF_LIMIT, submissions.IMAGE_LIMIT) + 65536
    if request.content_length is not None and request.content_length > limit:
        abort(413)
    if Request.max_content_length.fset:
        request.max_content_length = limit
        request.max_form_memory_size = submissions.TEXT_LIMIT + 65536
    else:  # Flask 2.3 and 3.0 have a read-only max_content_length.
        request.environ['wsgi.input'] = get_input_stream(request.environ, max_content_length=limit)


def _validate_csrf():
    supplied = request.form.get('csrf_token', '')
    if not session.get('submit_csrf') or not secrets.compare_digest(session['submit_csrf'].encode(), supplied.encode()):
        abort(403)


# ============ FUNCTIONS ============

def _create_submission(owner):
    if set(request.form) - {'paste_content', 'csrf_token'} or set(request.files) - {'file'}:
        raise ValueError('Only text or a file can be submitted.')
    if len(request.files.getlist('file')) > 1 or len(request.form.getlist('paste_content')) > 1:
        raise ValueError('Submit one input at a time.')
    return submissions.create(owner, request.form.get('paste_content', ''), request.files.get('file'))


def _history(owner, all_users, error=None):
    if all_users and not current_user.is_admin():
        abort(403)
    page = max(1, request.args.get('page', 1, type=int))
    rows, more = submissions.history(None if all_users else owner, page)
    if 'submit_csrf' not in session:
        session['submit_csrf'] = secrets.token_urlsafe(32)
    return render_template('submit_items.html', rows=rows, more=more, page=page, all_users=all_users, error=error,
                           csrf=session['submit_csrf'], text_formats=sorted(submissions.TEXT_FORMATS), text_limit=submissions.TEXT_LIMIT,
                           image_limit=submissions.IMAGE_LIMIT, pdf_limit=submissions.PDF_LIMIT)


@PasteSubmit.app_template_filter('submission_time')
def submission_time(milliseconds):
    return datetime.fromtimestamp(int(milliseconds) / 1000, timezone.utc).strftime('%Y-%m-%d %H:%M UTC')


# ============= ROUTES ==============

@PasteSubmit.get('/PasteSubmit/')
@login_required
@login_user_no_api
@no_cache
def PasteSubmit_page():
    return _history(current_user.get_user_id(), False)


@PasteSubmit.get('/PasteSubmit/all')
@login_required
@login_user_no_api
@no_cache
def all_submissions():
    return _history(current_user.get_user_id(), True)


@PasteSubmit.post('/PasteSubmit/submit')
@login_required
@login_user_no_api
def submit():
    _set_upload_limits()
    _validate_csrf()
    try:
        job_id = _create_submission(current_user.get_user_id())
    except ValueError as err:
        return _history(current_user.get_user_id(), False, str(err)), 400
    return redirect(url_for('.result', job_id=job_id), code=303)


@PasteSubmit.get('/PasteSubmit/result/<uuid:job_id>')
@login_required
@login_user_no_api
@no_cache
def result(job_id):
    data = submissions.result(str(job_id), current_user.get_user_id(), current_user.is_admin())
    if data is None:
        abort(404)
    if request.args.get('fragment') == '1':
        return render_template('submission_findings.html', job=data)
    return render_template('submission_result.html', job=data)
