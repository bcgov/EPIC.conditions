"""Condition model class.

Manages the Condition
"""
from sqlalchemy import (
    ARRAY, Boolean, CheckConstraint, Column, DateTime, Enum, ForeignKey, Integer, String, Text, and_, func
)
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import relationship
from condition_api.utils.enums import ConditionType

from .base_model import BaseModel


class Condition(BaseModel):
    """Definition of the Conditions entity."""

    __tablename__ = 'conditions'

    id = Column(Integer, primary_key=True, autoincrement=True)
    project_id = Column(String, ForeignKey('condition.projects.project_id', ondelete='CASCADE'), nullable=False)
    document_id = Column(String, ForeignKey('condition.documents.document_id', ondelete='CASCADE'), nullable=False)
    amended_document_id = Column(String,
                                 ForeignKey('condition.amendments.amended_document_id',
                                            ondelete='CASCADE'), nullable=True)
    correction_order_id = Column(String,
                                 ForeignKey('condition.documents.document_id', ondelete='CASCADE'),
                                 nullable=True, index=True)
    source_condition_id = Column(Integer, ForeignKey('condition.conditions.id'), nullable=True, index=True)
    condition_name = Column(Text, nullable=True)
    condition_number = Column(String(50), nullable=True)
    condition_text = Column(Text, nullable=True)
    topic_tags = Column(ARRAY(Text), nullable=True)
    subtopic_tags = Column(ARRAY(Text), nullable=True)
    effective_from = Column(DateTime, nullable=True)
    effective_to = Column(DateTime, nullable=True)
    is_approved = Column(Boolean, nullable=True)
    is_topic_tags_approved = Column(Boolean, nullable=True)
    is_condition_attributes_approved = Column(Boolean, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    is_standard_condition = Column(Boolean, nullable=True)
    requires_management_plan = Column(Boolean, nullable=True)
    requires_iem_terms = Column(Boolean, nullable=True)
    requires_report = Column(Boolean, nullable=True)
    condition_type = Column(
        Enum(ConditionType, name="condition_type_enum"),
        nullable=False,
        default=ConditionType.ADD,
    )

    # Establish a one-to-many relationship with subcondition
    subconditions = relationship('Subcondition', back_populates='condition', cascade='all, delete-orphan')

    __table_args__ = (
        CheckConstraint('amended_document_id IS NULL OR correction_order_id IS NULL',
                        name='ck_condition_single_holder'),
        {'schema': 'condition'}
    )

    @hybrid_property
    def holding_document_id(self):
        """The document or amendment whose page lists this condition."""
        return self.amended_document_id or self.correction_order_id or self.document_id

    @holding_document_id.expression
    def holding_document_id(cls):  # noqa: N805  # pylint: disable=no-self-argument
        """SQL form of holding_document_id, for use in queries."""
        return func.coalesce(cls.amended_document_id, cls.correction_order_id, cls.document_id)

    @hybrid_property
    def listing_document_id(self):
        """The main-list document this condition counts under."""
        return self.correction_order_id or self.document_id

    @listing_document_id.expression
    def listing_document_id(cls):  # noqa: N805  # pylint: disable=no-self-argument
        """SQL form of listing_document_id, for use in queries."""
        return func.coalesce(cls.correction_order_id, cls.document_id)

    @hybrid_property
    def is_original(self):
        """True when the condition is in neither an amendment nor a Correction Order."""
        return self.amended_document_id is None and self.correction_order_id is None

    @is_original.expression
    def is_original(cls):  # noqa: N805  # pylint: disable=no-self-argument
        """SQL form of is_original, for use in queries."""
        return and_(cls.amended_document_id.is_(None), cls.correction_order_id.is_(None))

    @classmethod
    def get_conditions_by_project_id(cls, project_id):
        """Get all conditions for a specific project by project_id."""
        return cls.query.filter_by(project_id=project_id).all()

    @classmethod
    def get_conditions_by_document_id(cls, document_id):
        """Get all conditions for a specific document by document_id."""
        return cls.query.filter_by(document_id=document_id).all()

    @classmethod
    def get_by_id(cls, condition_id):
        """Get project by project_id."""
        return cls.query.filter_by(id=condition_id).first()
