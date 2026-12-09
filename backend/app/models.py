"""SQLite records and independently searchable inspection projections."""
from sqlalchemy import JSON, ForeignKey, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class InspectionRow(Base):
    __tablename__ = "inspections"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    reference: Mapped[str] = mapped_column(String(120), unique=True)
    updated_at: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict] = mapped_column(JSON)


class InspectionProjection:
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    inspection_id: Mapped[str] = mapped_column(ForeignKey("inspections.id", ondelete="CASCADE"), index=True)
    payload: Mapped[dict] = mapped_column(JSON)


class DocumentRow(InspectionProjection, Base):
    __tablename__ = "documents"
    asset_path: Mapped[str] = mapped_column(String(400))


class ProductRow(InspectionProjection, Base):
    __tablename__ = "products"


class InvoiceRow(InspectionProjection, Base):
    __tablename__ = "invoices"


class InvoiceLineRow(InspectionProjection, Base):
    __tablename__ = "invoice_lines"


class FieldRow(InspectionProjection, Base):
    __tablename__ = "extracted_fields"


class FindingRow(InspectionProjection, Base):
    __tablename__ = "findings"


class DiscrepancyRow(InspectionProjection, Base):
    __tablename__ = "discrepancies"


class RecommendationRow(InspectionProjection, Base):
    __tablename__ = "recommendations"


class ReviewRow(InspectionProjection, Base):
    __tablename__ = "reviews"


class AuditRow(InspectionProjection, Base):
    __tablename__ = "audit_events"


class ReportRow(InspectionProjection, Base):
    __tablename__ = "generated_reports"
    asset_path: Mapped[str] = mapped_column(String(400))


class ChecklistRow(Base):
    __tablename__ = "checklists"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)


class RuleRow(Base):
    __tablename__ = "compliance_rules"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    checklist_id: Mapped[str] = mapped_column(ForeignKey("checklists.id", ondelete="CASCADE"), index=True)
    payload: Mapped[dict] = mapped_column(JSON)


class SettingRow(Base):
    __tablename__ = "workspace_settings"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class AutomationRow(Base):
    __tablename__ = "automation_events"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    at: Mapped[str] = mapped_column(String(40), index=True)
    payload: Mapped[dict] = mapped_column(JSON)


class ExtractionJob(Base):
    __tablename__ = "extraction_jobs"
    id: Mapped[str] = mapped_column(String(200), primary_key=True)
    inspection_id: Mapped[str] = mapped_column(ForeignKey("inspections.id", ondelete="CASCADE"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    started_at: Mapped[str] = mapped_column(String(40))
    result: Mapped[dict | None] = mapped_column(JSON, nullable=True)


def migrate(engine):
    """Apply forward-only SQLite migrations while holding the writer lock."""
    with engine.connect() as connection:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
        if version > 2:
            raise RuntimeError("The workspace uses a newer database schema")
        if version == 0:
            Base.metadata.create_all(connection)
        if version <= 1:
            connection.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_extraction_jobs_inspection ON extraction_jobs (inspection_id)")
        connection.exec_driver_sql("PRAGMA user_version = 2")
        connection.commit()

