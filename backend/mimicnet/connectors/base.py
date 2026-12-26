"""Common connector contract. The agents never see a platform API, only this interface."""


class SendError(Exception):
    pass


class Connector:
    name = ""
    label = ""
    supports = ()          # functions implemented
    needs = ()             # (secret name, label shown to the investigator)
    limits = ""

    def __init__(self, svc):
        self.svc = svc
        self.state, self.reason, self.account = "Pending Approval", "No credentials saved yet.", ""

    def missing(self):
        return [label for key, label in self.needs if not self.svc.sec.get(key)]

    async def connect(self):
        """Validate credentials with the platform and begin receiving."""

    async def close(self):
        """Stop receiving."""

    async def send(self, conv, text):
        """Send one message; return the platform's message ID. Raises SendError with a readable reason."""
        raise SendError("Sending is not supported here.")

    def status(self):
        c = self.svc.db.one("SELECT * FROM platform_state WHERE platform=?", self.name) or {}
        rec, sent = c.get("received", 0), c.get("sent", 0)
        return dict(platform=self.name, label=self.label, status=self.state, reason=self.reason, account=self.account,
                    received=rec, sent=sent, verified=self.state == "Connected" and rec > 0 and sent > 0,
                    supports=list(self.supports), limits=self.limits,
                    fields=[dict(key=k, label=l, saved=bool(self.svc.sec.get(k))) for k, l in self.needs])
