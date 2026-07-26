from config import settings


def get_transfer_number(department: str) -> str | None:
    return settings.DEPT_NUMBERS.get(department) or None
