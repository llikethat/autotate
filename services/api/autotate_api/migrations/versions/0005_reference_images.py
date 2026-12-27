"""reference images

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

TASK_TYPES = (
    "roto",
    "garbage_matte",
    "core_matte",
    "paint_marker",
    "paint_wire_rig",
    "paint_object",
    "paint_shadow",
    "clean_plate",
    "paint_cleanup",
    "other",
)


def upgrade() -> None:
    """Apply this revision."""
    op.create_table(
        "reference",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column(
            "level",
            sa.Enum("sequence", "shot", name="referencelevel", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column("owner_id", sa.Integer(), nullable=False),
        sa.Column("image_path", sa.Text(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reference")),
    )
    op.create_index(op.f("ix_reference_owner_id"), "reference", ["owner_id"])
    op.create_table(
        "reference_region",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("reference_id", sa.Integer(), nullable=False),
        sa.Column(
            "task_type",
            sa.Enum(*TASK_TYPES, name="tasktype", native_enum=False, length=32),
            nullable=False,
        ),
        sa.Column("polygon", sa.JSON(), nullable=False),
        sa.Column("bbox", sa.JSON(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("target_phrase", sa.String(length=128), nullable=False),
        sa.ForeignKeyConstraint(
            ["reference_id"],
            ["reference.id"],
            name=op.f("fk_reference_region_reference_id_reference"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reference_region")),
    )
    op.create_index(op.f("ix_reference_region_reference_id"), "reference_region", ["reference_id"])
    with op.batch_alter_table("scope_item", schema=None) as batch_op:
        batch_op.add_column(sa.Column("reference_region_id", sa.Integer(), nullable=True))
        batch_op.create_index(
            batch_op.f("ix_scope_item_reference_region_id"), ["reference_region_id"]
        )
        batch_op.create_foreign_key(
            batch_op.f("fk_scope_item_reference_region_id_reference_region"),
            "reference_region",
            ["reference_region_id"],
            ["id"],
            ondelete="CASCADE",
        )


def downgrade() -> None:
    """Revert this revision."""
    with op.batch_alter_table("scope_item", schema=None) as batch_op:
        batch_op.drop_constraint(
            batch_op.f("fk_scope_item_reference_region_id_reference_region"), type_="foreignkey"
        )
        batch_op.drop_index(batch_op.f("ix_scope_item_reference_region_id"))
        batch_op.drop_column("reference_region_id")
    op.drop_index(op.f("ix_reference_region_reference_id"), table_name="reference_region")
    op.drop_table("reference_region")
    op.drop_index(op.f("ix_reference_owner_id"), table_name="reference")
    op.drop_table("reference")
