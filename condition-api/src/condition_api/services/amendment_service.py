# Copyright © 2024 Province of British Columbia
#
# Licensed under the Apache License, Version 2.0 (the 'License');
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an 'AS IS' BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.


"""Service for amendment management."""
import uuid
from datetime import date

from condition_api.models.amendment import Amendment
from condition_api.models.db import db
from condition_api.models.document import Document
from condition_api.utils.enums import DocumentType


class AmendmentService:
    """Service for managing amendment-related operations."""

    @staticmethod
    def create_amendment(document_id, amendment):
        """Create a new amendment document"""
        parent = Document.get_by_id(document_id)
        if parent and parent.document_type_id == DocumentType.CorrectionOrder:
            raise ValueError("A Correction Order can't be amended.")

        amended_document_id = amendment.get("amended_document_id")
        is_latest_amendment_added = amendment.get("is_latest_amendment_added")
        if not amended_document_id:
            # Generate a random ID using UUID and convert it to a string
            amended_document_id = uuid.uuid4().hex

        date_issued = amendment.get("date_issued")
        if not date_issued:
            date_issued = date.today()

        if is_latest_amendment_added:
            AmendmentService._update_document(document_id, is_latest_amendment_added)

        new_amendment = Amendment(
            document_id=document_id,
            date_issued=date_issued,
            amended_document_id=amended_document_id,
            amendment_name=amendment.get("amendment_name"),
            amendment_link=amendment.get("amendment_link"),
            document_type_id=DocumentType.Amendment
        )
        db.session.add(new_amendment)
        db.session.flush()

        db.session.commit()
        return new_amendment

    @staticmethod
    def get_amendments_for_project(project_id: str) -> list:
        """Return all amendments for a given project from the database."""
        return (
            db.session.query(Amendment)
            .join(Document, Amendment.document_id == Document.id)
            .filter(Document.project_id == project_id)
            .all()
        )

    @staticmethod
    def get_amendment_names_for_project(project_id: str) -> list[str]:
        """Return sorted unique names of a project's amendments and active Correction Orders."""
        amendments = AmendmentService.get_amendments_for_project(project_id)
        correction_orders = db.session.query(Document.document_label).filter(
            Document.project_id == project_id,
            Document.document_type_id == DocumentType.CorrectionOrder,
            Document.is_active.is_(True),
        )
        names = {a.amendment_name for a in amendments} | {order.document_label for order in correction_orders}
        return sorted(name for name in names if name)

    @staticmethod
    def _update_document(document_id, is_latest_amendment_added):
        """Update a SQLAlchemy model instance from a dictionary."""
        document = Document.get_by_id(document_id)
        if not document:
            raise ValueError(f"Document with ID {document_id} does not exist.")
        document.is_latest_amendment_added = is_latest_amendment_added
        db.session.flush()
