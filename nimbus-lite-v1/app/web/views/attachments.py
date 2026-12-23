import os

from flask import send_file

from app.core.http import area_root


class AttachmentService:
    def download(self, actor, filename):
        directory = str(area_root(actor, "files")) + os.sep
        return send_file(directory + filename)
