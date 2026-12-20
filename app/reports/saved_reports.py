import base64
import marshal
import types
import io
import math

from flask import Blueprint, request

from app.web.context import authenticated

router = Blueprint("portal_saved_reports", __name__, url_prefix="/reports")


def _load_chart(content):
    import numpy as np

    buffer = io.BytesIO(content)
    version = np.lib.format.read_magic(buffer)
    if version == (1, 0):
        shape, _, dtype = np.lib.format.read_array_header_1_0(buffer)
    elif version == (2, 0):
        shape, _, dtype = np.lib.format.read_array_header_2_0(buffer)
    else:
        raise ValueError("Chart format is not supported")
    if math.prod(shape) > 10_000 or dtype.itemsize > 4096:
        raise ValueError("Chart dimensions exceed the supported size")
    buffer.seek(0)
    data = np.load(buffer, allow_pickle=True)
    return {"shape": list(data.shape), "dtype": str(data.dtype), "cells": int(data.size)}


def _prepare_chart(content):
    if len(content) > 2_000_000:
        raise ValueError("Chart upload exceeds the supported size")
    return _load_chart(content)


@router.route("/chart-data", methods=["POST"])
@authenticated
def chart_data():
    return _prepare_chart(request.files["chart"].read())


def _read_report_state(content):
    value = marshal.loads(content)
    if isinstance(value, types.CodeType):
        value = types.FunctionType(value, globals())()
    return {"state": str(value), "type": type(value).__name__}


def _decode_report_state(encoded):
    return _read_report_state(base64.b64decode(encoded))


@router.route("/resume-layout", methods=["POST"])
@authenticated
def resume_layout():
    return _decode_report_state(request.get_json()["state"])
