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
"""API endpoints for managing a document resource."""

from http import HTTPStatus

from flask import request
from flask_cors import cross_origin
from flask_restx import Namespace, Resource

from marshmallow import ValidationError

from condition_api.models.document_type import DocumentType
from condition_api.models.project import Project
from condition_api.schemas.document import DocumentLabelSchema, DocumentSchema, DocumentTypeSchema
from condition_api.services.document_service import DocumentService
from condition_api.utils.roles import EpicConditionRole
from condition_api.utils.util import allowedorigins, cors_preflight

from .apihelper import Api as ApiHelper
from ..auth import auth

API = Namespace("documents", description="Endpoints for Document Management")
"""Custom exception messages
"""

document_model = ApiHelper.convert_ma_schema_to_restx_model(
    API, DocumentSchema(), "Document"
)


@cors_preflight("GET, POST, OPTIONS")
@API.route("/project/<string:project_id>", methods=["GET", "POST", "OPTIONS"])
class DocumentsResource(Resource):
    """Resource for Document Management"""

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Create new documents")
    @API.response(code=HTTPStatus.OK, model=document_model, description="Create documents")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def post(project_id):
        """Create a new document."""
        try:
            project_data = Project.get_by_id(project_id)
            if not project_data:
                return {"message": "No projects found"}, HTTPStatus.NOT_FOUND

            documents_data = DocumentSchema().load(API.payload)
            created_document = DocumentService.create_document(project_id, documents_data)

            # Call dump on the schema instance
            return DocumentSchema().dump(created_document), HTTPStatus.OK
        except ValueError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Get all documents")
    @API.response(code=HTTPStatus.OK, model=document_model, description="Get all documents")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.VIEW_CONDITIONS.value, EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def get(project_id):
        """Get all documents."""
        try:
            document_id = request.args.get("documentId")
            document_type = request.args.get("documentType")
            document_category_id = request.args.get("documentCategoryId")
            documents = DocumentService.get_all_documents_by_project_id(
                project_id, document_id, document_type, document_category_id
            )
            if not documents:
                return {}

            return DocumentSchema(many=True).dump(documents), HTTPStatus.OK
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST


@cors_preflight("GET, OPTIONS")
@API.route("/project/<string:project_id>/labels", methods=["GET", "OPTIONS"])
class DocumentLabelsResource(Resource):
    """Resource for fetching document labels for a project."""

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Get document labels for a project")
    @API.response(code=HTTPStatus.OK, description="Get document labels")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.VIEW_CONDITIONS.value, EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def get(project_id):
        """Fetch document_id and document_label for all documents of a project."""
        try:
            document_type_id = request.args.get("documentTypeId", type=int)
            labels = DocumentService.get_document_labels_by_project(project_id, document_type_id)
            return DocumentLabelSchema(many=True).dump(labels), HTTPStatus.OK
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST


@cors_preflight("GET, OPTIONS")
@API.route("/project/<string:project_id>/available", methods=["GET", "OPTIONS"])
class AvailableDocumentsResource(Resource):
    """Resource for fetching inactive (available to add) documents for a project."""

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Get available documents for a project")
    @API.response(code=HTTPStatus.OK, model=document_model, description="Get available documents")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.VIEW_CONDITIONS.value, EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def get(project_id):
        """Fetch inactive documents for a project that can be added."""
        try:
            documents = DocumentService.get_available_documents(project_id)
            return DocumentSchema(many=True).dump(documents), HTTPStatus.OK
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST


@cors_preflight("PATCH, OPTIONS")
@API.route("/<string:document_id>/activate", methods=["PATCH", "OPTIONS"])
class ActivateDocumentResource(Resource):
    """Resource for activating a document."""

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Activate a document")
    @API.response(code=HTTPStatus.OK, model=document_model, description="Activate document")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def patch(document_id):
        """Activate a document to make it visible."""
        try:
            document = DocumentService.activate_document(document_id)
            if not document:
                return {"message": "Document not found"}, HTTPStatus.NOT_FOUND
            return DocumentSchema().dump({
                "document_id": document.document_id,
                "document_label": document.document_label,
                "is_active": document.is_active,
            }), HTTPStatus.OK
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST


@cors_preflight("GET, OPTIONS")
@API.route("/type", methods=["GET", "OPTIONS"])
class DocumentTypeResource(Resource):
    """Resource for Document Type Management"""

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Get all document type")
    @API.response(code=HTTPStatus.OK, model=document_model, description="Get all document type")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.VIEW_CONDITIONS.value, EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def get():
        """Get all document type."""
        try:
            document_type = DocumentType.get_all()
            if not document_type:
                return {}

            return DocumentTypeSchema(many=True).dump(document_type), HTTPStatus.OK
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST


@cors_preflight("PATCH, OPTIONS")
@API.route("/<string:document_id>/details", methods=["PATCH", "OPTIONS"])
class DocumentDetailsResource(Resource):
    """Resource for updating the full details of an existing document."""

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Update document details")
    @API.response(code=HTTPStatus.OK, model=document_model, description="Update document details")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def patch(document_id):
        """Update an existing document's details (used for manual entry transfer)."""
        try:
            documents_data = DocumentSchema().load(API.payload, partial=True)
            updated_document = DocumentService.update_document_details(document_id, documents_data)
            return DocumentSchema().dump(updated_document), HTTPStatus.OK
        except ValueError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST


@cors_preflight("GET, PATCH, OPTIONS")
@API.route("/<string:document_id>", methods=["GET", "PATCH", "OPTIONS"])
class DocumentResource(Resource):
    """Resource for fetching document details."""

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Get document details")
    @API.response(code=HTTPStatus.CREATED, model=document_model, description="Get document details")
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @auth.has_one_of_roles([EpicConditionRole.VIEW_CONDITIONS.value, EpicConditionRole.MANAGE_CONDITIONS.value])
    @cross_origin(origins=allowedorigins())
    def get(document_id):
        """Fetch document details by document ID."""
        try:
            document_details = DocumentService.get_document_details(document_id)
            if not document_details:
                return {}

            # Call dump on the schema instance
            return DocumentSchema().dump(document_details), HTTPStatus.OK
        except ValidationError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST

    @staticmethod
    @ApiHelper.swagger_decorators(API, endpoint_description="Edit document label")
    @API.response(
        code=HTTPStatus.OK, model=document_model, description="Edit document"
    )
    @API.response(HTTPStatus.BAD_REQUEST, "Bad Request")
    @cross_origin(origins=allowedorigins())
    @auth.has_one_of_roles([EpicConditionRole.MANAGE_CONDITIONS.value])
    def patch(document_id):
        """Edit document label."""
        try:
            request_data = request.get_json()
            document_label = str(request_data.get("document_label", ""))
            updated_document = DocumentService.update_document(document_id, document_label)
            return DocumentSchema().dump(updated_document), HTTPStatus.OK
        except ValueError as err:
            return {"message": str(err)}, HTTPStatus.BAD_REQUEST
