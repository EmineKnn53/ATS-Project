"""ESE İş Başvuru ve Aday Takip Sistemi veritabanı modelleri."""

from sqlalchemy import CheckConstraint

from extensions import db

# ============================================================
# 1. USER MODELİ
# ============================================================


class User(db.Model):
    """Sistemdeki aday ve insan kaynakları kullanıcıları."""

    __tablename__ = "users"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    first_name = db.Column(
        db.String(100),
        nullable=False,
    )

    last_name = db.Column(
        db.String(100),
        nullable=False,
    )

    email = db.Column(
        db.String(254).with_variant(db.String(254, collation="NOCASE"), "sqlite"),
        unique=True,
        nullable=False,
    )

    password_hash = db.Column(
        db.String(255),
        nullable=False,
    )

    role = db.Column(
        db.String(20),
        nullable=False,
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    __table_args__ = (
        CheckConstraint(
            "role IN ('candidate', 'hr')",
            name="ck_users_role",
        ),
        CheckConstraint(
            "LENGTH(TRIM(first_name)) BETWEEN 1 AND 100",
            name="ck_users_first_name",
        ),
        CheckConstraint(
            "LENGTH(TRIM(last_name)) BETWEEN 1 AND 100",
            name="ck_users_last_name",
        ),
        CheckConstraint(
            "LENGTH(email) BETWEEN 1 AND 254",
            name="ck_users_email_length",
        ),
        CheckConstraint(
            "email COLLATE BINARY = LOWER(TRIM(email))",
            name="ck_users_email_normalized",
        ).ddl_if(dialect="sqlite"),
        CheckConstraint(
            "email = LOWER(TRIM(email))",
            name="ck_users_email_normalized",
        ).ddl_if(dialect="postgresql"),
        CheckConstraint(
            "LENGTH(password_hash) BETWEEN 1 AND 255",
            name="ck_users_password_hash",
        ),
    )


# ============================================================
# 2. RECOVERY CODE MODELİ
# ============================================================


class RecoveryCode(db.Model):
    """Kullanıcıların şifre kurtarma kodlarını saklar."""

    __tablename__ = "recovery_codes"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )

    code_hash = db.Column(
        db.String(255),
        nullable=False,
    )

    is_used = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    used_at = db.Column(
        db.DateTime,
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "LENGTH(code_hash) BETWEEN 1 AND 255",
            name="ck_recovery_code_hash",
        ),
        CheckConstraint(
            "is_used IN (FALSE, TRUE)",
            name="ck_recovery_is_used",
        ),
        CheckConstraint(
            "(is_used = FALSE AND used_at IS NULL) "
            "OR (is_used = TRUE AND used_at IS NOT NULL)",
            name="ck_recovery_usage",
        ),
    )


# ============================================================
# 3. JOB POSTING MODELİ
# ============================================================


class JobPosting(db.Model):
    """İnsan kaynakları tarafından oluşturulan iş ilanları."""

    __tablename__ = "job_postings"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    title = db.Column(
        db.String(150),
        nullable=False,
    )

    department = db.Column(
        db.String(100),
        nullable=False,
    )

    location = db.Column(
        db.String(150),
        nullable=False,
    )

    work_type = db.Column(
        db.String(20),
        nullable=False,
    )

    short_description = db.Column(
        db.String(300),
        nullable=True,
    )

    description = db.Column(
        db.Text,
        nullable=False,
    )

    requirements = db.Column(
        db.Text,
        nullable=False,
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="draft",
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    __table_args__ = (
        CheckConstraint(
            "LENGTH(TRIM(title)) BETWEEN 1 AND 150",
            name="ck_job_title",
        ),
        CheckConstraint(
            "LENGTH(TRIM(department)) BETWEEN 1 AND 100",
            name="ck_job_department",
        ),
        CheckConstraint(
            "LENGTH(TRIM(location)) BETWEEN 1 AND 150",
            name="ck_job_location",
        ),
        CheckConstraint(
            "work_type IN ('office', 'remote', 'hybrid')",
            name="ck_job_work_type",
        ),
        CheckConstraint(
            "short_description IS NULL " "OR LENGTH(short_description) <= 300",
            name="ck_job_short_description",
        ),
        CheckConstraint(
            "LENGTH(TRIM(description)) > 0",
            name="ck_job_description",
        ),
        CheckConstraint(
            "LENGTH(TRIM(requirements)) > 0",
            name="ck_job_requirements",
        ),
        CheckConstraint(
            "status IN ('draft', 'open', 'closed')",
            name="ck_job_status",
        ),
    )


# ============================================================
# 4. APPLICATION MODELİ
# ============================================================


class Application(db.Model):
    """Adayların iş ilanlarına yaptığı başvurular."""

    __tablename__ = "applications"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    candidate_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    job_posting_id = db.Column(
        db.Integer,
        db.ForeignKey("job_postings.id", ondelete="RESTRICT"),
        nullable=False,
    )

    cv_path = db.Column(
        db.String(500),
        nullable=False,
    )

    cv_original_name = db.Column(
        db.String(255),
        nullable=False,
    )

    cover_letter = db.Column(
        db.Text,
        nullable=True,
    )

    status = db.Column(
        db.String(30),
        nullable=False,
        default="received",
    )

    applied_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
        onupdate=db.func.current_timestamp(),
    )

    __table_args__ = (
        db.UniqueConstraint(
            "candidate_id",
            "job_posting_id",
            name="uq_candidate_job",
        ),
        CheckConstraint(
            "LENGTH(TRIM(cv_path)) BETWEEN 1 AND 500",
            name="ck_application_cv_path",
        ),
        CheckConstraint(
            "LENGTH(TRIM(cv_original_name)) BETWEEN 1 AND 255",
            name="ck_application_cv_name",
        ),
        CheckConstraint(
            "status IN ("
            "'received', "
            "'under_review', "
            "'interview', "
            "'accepted', "
            "'rejected', "
            "'withdrawn'"
            ")",
            name="ck_application_status",
        ),
    )


# ============================================================
# 5. INTERVIEW MODELİ
# ============================================================


class Interview(db.Model):
    """Aday mülakatlarını ve değerlendirme sonuçlarını saklar."""

    __tablename__ = "interviews"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    application_id = db.Column(
        db.Integer,
        db.ForeignKey("applications.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )

    scheduled_at = db.Column(
        db.DateTime,
        unique=True,
        nullable=False,
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="scheduled",
    )

    result = db.Column(
        db.String(20),
        nullable=True,
    )

    evaluation_note = db.Column(
        db.Text,
        nullable=True,
    )

    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    completed_at = db.Column(
        db.DateTime,
        nullable=True,
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'completed')",
            name="ck_interview_status",
        ),
        CheckConstraint(
            "result IS NULL " "OR result IN ('positive', 'negative')",
            name="ck_interview_result",
        ),
        CheckConstraint(
            "(status = 'scheduled' "
            "AND result IS NULL "
            "AND completed_at IS NULL) "
            "OR "
            "(status = 'completed' "
            "AND result IS NOT NULL "
            "AND completed_at IS NOT NULL)",
            name="ck_interview_completion",
        ),
    )


# ============================================================
# 6. APPLICATION STATUS HISTORY MODELİ
# ============================================================


class ApplicationStatusHistory(db.Model):
    """Başvuruların durum değişikliklerini kayıt altında tutar."""

    __tablename__ = "application_status_history"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    application_id = db.Column(
        db.Integer,
        db.ForeignKey("applications.id", ondelete="RESTRICT"),
        nullable=False,
    )

    old_status = db.Column(
        db.String(30),
        nullable=True,
    )

    new_status = db.Column(
        db.String(30),
        nullable=False,
    )

    changed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    changed_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    __table_args__ = (
        CheckConstraint(
            "old_status IS NULL OR old_status IN "
            "('received', 'under_review', 'interview', "
            "'accepted', 'rejected', 'withdrawn')",
            name="ck_application_history_old_status",
        ),
        CheckConstraint(
            "new_status IN "
            "('received', 'under_review', 'interview', "
            "'accepted', 'rejected', 'withdrawn')",
            name="ck_application_history_new_status",
        ),
        CheckConstraint(
            "old_status IS NULL OR old_status <> new_status",
            name="ck_application_history_change",
        ),
        CheckConstraint(
            "old_status IS NOT NULL OR new_status = 'received'",
            name="ck_application_history_initial",
        ),
    )


# ============================================================
# 7. JOB STATUS HISTORY MODELİ
# ============================================================


class JobStatusHistory(db.Model):
    """İş ilanlarının durum değişikliklerini kayıt altında tutar."""

    __tablename__ = "job_status_history"

    id = db.Column(
        db.Integer,
        primary_key=True,
    )

    job_posting_id = db.Column(
        db.Integer,
        db.ForeignKey("job_postings.id", ondelete="CASCADE"),
        nullable=False,
    )

    old_status = db.Column(
        db.String(20),
        nullable=True,
    )

    new_status = db.Column(
        db.String(20),
        nullable=False,
    )

    changed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    changed_at = db.Column(
        db.DateTime,
        nullable=False,
        server_default=db.func.current_timestamp(),
    )

    __table_args__ = (
        CheckConstraint(
            "old_status IS NULL OR old_status IN " "('draft', 'open', 'closed')",
            name="ck_job_history_old_status",
        ),
        CheckConstraint(
            "new_status IN ('draft', 'open', 'closed')",
            name="ck_job_history_new_status",
        ),
        CheckConstraint(
            "old_status IS NULL OR old_status <> new_status",
            name="ck_job_history_change",
        ),
        CheckConstraint(
            "old_status IS NOT NULL OR new_status = 'draft'",
            name="ck_job_history_initial",
        ),
    )


# ============================================================
# 8. JOB EDIT HISTORY (ILAN DÜZENLEME GECMISI)
# ============================================================


class JobEditHistory(db.Model):
    """İlanın metinsel alanlarındaki değişiklikleri yapan İK ile saklar."""

    __tablename__ = "job_edit_history"

    id = db.Column(db.Integer, primary_key=True)
    job_posting_id = db.Column(
        db.Integer, db.ForeignKey("job_postings.id", ondelete="CASCADE"),
        nullable=False, index=True,
    )
    changed_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    # JSON: {"title": {"before": "...", "after": "..."}, ...}
    changes_json = db.Column(db.Text, nullable=False)
    changed_at = db.Column(
        db.DateTime, nullable=False,
        server_default=db.func.current_timestamp(),
    )

    __table_args__ = (
        CheckConstraint(
            "LENGTH(changes_json) > 2", name="ck_job_edit_changes"
        ),
    )