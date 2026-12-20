from app.core.datastore import RecordStore


class ScheduleService:
    def import_schedule(self, workspace, session, payload):
        import jsonpickle

        schedule = jsonpickle.decode(payload)
        if not isinstance(schedule, dict):
            raise ValueError("A schedule must contain an object")
        return RecordStore(session).create(
            workspace, "schedule",
            {"name": str(schedule.get("name", "Imported job")), "details": str(schedule)},
        )
