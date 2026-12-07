#!/usr/bin/env python3
# -*-coding:UTF-8 -*

"""Routes for images."""

import os
import sys
from io import BytesIO

from flask import render_template, request, Blueprint, abort, send_from_directory
from flask_login import login_required
from PIL import Image as PILImage
from PIL import UnidentifiedImageError
from redis.exceptions import RedisError

# Import Role_Manager
from Role_Manager import login_read_only, no_cache

sys.path.append(os.environ['AIL_BIN'])
##################################
# Import Project packages
##################################
from lib.objects import Images
from lib import image_similarity

from blueprints.objects_browse import browse_objects

# ============ BLUEPRINT ============
objects_image = Blueprint('objects_image', __name__, template_folder=os.path.join(os.environ['AIL_FLASK'], 'templates/objects/image'))

# ============ VARIABLES ============
IMAGE_SIMILARITY_UPLOAD_MAX_SIZE = 5_000_000
IMAGE_SIMILARITY_REQUEST_OVERHEAD = 64 * 1024
IMAGE_SIMILARITY_MAX_PIXELS = 25_000_000


# ============ FUNCTIONS ============

# ============= ROUTES ==============
@objects_image.route('/image/<path:filename>')
@login_required
@login_read_only
@no_cache
def image(filename):
    if not filename:
        abort(404)
    filename = filename.replace('/', '')
    if not 64 <= len(filename) <= 70 or not filename.isascii() or not filename.isalnum():
        abort(404)
    image = Images.Image(filename)
    return send_from_directory(Images.IMAGE_FOLDER, image.get_rel_path(), as_attachment=False, mimetype='image')


@objects_image.route("/objects/images", methods=['GET'])
@login_required
@login_read_only
def objects_images():
    return browse_objects('image')


@objects_image.route('/objects/images/similarity/search', methods=['GET', 'POST'])
@login_required
@login_read_only
def objects_images_similarity_search():
    result = None
    error = None

    if request.method == 'POST':
        request_limit = IMAGE_SIMILARITY_UPLOAD_MAX_SIZE + IMAGE_SIMILARITY_REQUEST_OVERHEAD
        if request.content_length is None:
            error = 'The upload size could not be determined.'
        elif request.content_length > request_limit:
            error = 'The uploaded image exceeds the 5 MB limit.'
        else:
            upload = request.files.get('image')
            if not upload or not upload.filename:
                error = 'Please select an image.'
            else:
                content = upload.stream.read(IMAGE_SIMILARITY_UPLOAD_MAX_SIZE + 1)
                if not content:
                    error = 'The uploaded image is empty.'
                elif len(content) > IMAGE_SIMILARITY_UPLOAD_MAX_SIZE:
                    error = 'The uploaded image exceeds the 5 MB limit.'
                else:
                    try:
                        with PILImage.open(BytesIO(content)) as image_file:
                            if image_file.width * image_file.height > IMAGE_SIMILARITY_MAX_PIXELS:
                                error = 'The uploaded image dimensions are too large.'
                            else:
                                result = image_similarity.search_image(image_file)
                    except (OSError, UnidentifiedImageError, PILImage.DecompressionBombError):
                        error = 'The uploaded file is not a valid supported image.'
                    except ValueError as err:
                        error = str(err)
                    except RedisError:
                        error = 'Image similarity storage is unavailable.'

    return render_template(
        'ImageSimilaritySearch.html',
        result=result,
        error=error,
        upload_max_size=IMAGE_SIMILARITY_UPLOAD_MAX_SIZE,
    )
