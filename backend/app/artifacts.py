from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as db
from .reports import package
from .workspace import WorkspaceError, safe_name, timestamp


def list_reports(workspace, inspection_id=None):
    with Session(workspace.engine) as session:
        statement = select(db.ReportRow)
        if inspection_id:
            statement = statement.where(db.ReportRow.inspection_id == inspection_id)
        return [row.payload for row in session.scalars(statement)]


def read_report(workspace, inspection_id, format):
    with Session(workspace.engine) as session:
        row = session.get(db.ReportRow, f"{inspection_id}:{format}")
        if row is None:
            raise WorkspaceError("Saved report not found.", 404)
        path = workspace.resolve(row.asset_path)
        if not path.is_file():
            raise WorkspaceError("Saved report is missing from local disk.", 410)
        return path, row.payload


def generate_report(workspace, key, format):
    record = workspace.get(key)
    try:
        sources = {item.id: workspace.document(item.id)[0] for item in record.documents}
        data = package(record, sources, format, list_reports(workspace, key))
    except (OSError, ValueError) as error:
        raise WorkspaceError("A source file is unavailable or the report exceeds the supported size.", 422) from error
    filename = safe_name(record.reference) + "." + format
    metadata = {"inspectionId": key, "filename": filename, "format": format,
                "revision": record.updatedAt, "generatedAt": timestamp()}
    asset = None
    old = None
    try:
        with workspace.write() as session:
            current = workspace.get(key, session)
            if current.updatedAt != record.updatedAt:
                raise WorkspaceError("The inspection changed while rendering. Generate the report again.", 409)
            db_key = f"{key}:{format}"
            row = session.get(db.ReportRow, db_key)
            old = row.asset_path if row is not None else None
            asset = workspace.put_asset(f"reports/{key}", filename, data)
            session.merge(db.ReportRow(id=db_key, inspection_id=key, asset_path=asset, payload=metadata))
    except BaseException:
        if asset:
            workspace.resolve(asset).unlink(missing_ok=True)
        raise
    if old:
        workspace.resolve(old).unlink(missing_ok=True)
    return data, metadata

