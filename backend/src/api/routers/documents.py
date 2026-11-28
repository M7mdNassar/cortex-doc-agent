from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from src.api.dependencies.providers import (
    get_delete_doc_uc,
    get_list_docs_uc,
    get_upload_doc_uc,
)
from src.application.use_cases.delete_document import DeleteDocumentUseCase
from src.application.use_cases.list_documents import ListDocumentsUseCase
from src.application.use_cases.upload_document import UploadDocumentUseCase
from src.core.errors import ValidationError
from src.domain.value_objects.document_id import DocumentId

router = APIRouter()

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
ALLOWED_EXTENSIONS = {
    "pdf",
    "docx",
    "txt",
    "md",
    "png",
    "jpg",
    "jpeg",
    "webp",
    "tiff",
    "tif",
    "bmp",
}


@router.post("")
async def upload_document(
    file: Annotated[UploadFile, File()],
    uc: Annotated[UploadDocumentUseCase, Depends(get_upload_doc_uc)],
) -> dict[str, str]:
    filename = file.filename
    if not filename:
        raise ValidationError("Uploaded file must have a filename.")

    file_type = filename.rsplit(".", 1)[-1].lower() if "." in filename else "txt"
    if file_type not in ALLOWED_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file type '.{file_type}'. "
            f"Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )

    content = await file.read()
    if not content:
        raise ValidationError("Uploaded file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ValidationError(
            f"File too large ({len(content) // (1024 * 1024)} MB). "
            f"Max: {MAX_UPLOAD_BYTES // (1024 * 1024)} MB."
        )

    doc, job = await uc.execute(filename, file_type, content)
    return {
        "document_id": str(doc.id),
        "job_id": job.job_id,
        "status": job.status.value,  # ← real status, not hard-coded "queued"
    }


@router.get("")
async def list_documents(
    uc: Annotated[ListDocumentsUseCase, Depends(get_list_docs_uc)],
) -> dict[str, list[dict[str, str | int | None]]]:
    docs = await uc.execute()
    return {
        "items": [
            {
                "id": str(d.id),
                "name": d.name,
                "status": d.status.value,
                "page_count": d.page_count,
                "error_message": d.error_message,
            }
            for d in docs
        ]
    }


@router.delete("/{doc_id}")
async def delete_document(
    doc_id: str,
    uc: Annotated[DeleteDocumentUseCase, Depends(get_delete_doc_uc)],
) -> dict[str, str]:
    await uc.execute(DocumentId(doc_id))
    return {"status": "deleted"}
