import logging

import paramiko


class LocalSSHClient(paramiko.SSHClient):
    def _log(self, level, message):
        logging.getLogger("nimbus.ssh").log(level, message)
