import os

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, Response
from fastapi.responses import FileResponse

from app.services.consents import consent_exists
from app.services import kyc_service
from core.engine import DATA_DIR

router = APIRouter(prefix="/api/kyc", tags=["kyc"])

ALLOWED_TYPES = {"image/png", "image/jpeg"}
MAX_BYTES = 5 * 1024 * 1024
DOC_TYPES = {"gst_certificate", "udyam_certificate", "signatory_id", "address_proof"}


@router.post("/upload")
async def upload(
    consent_id: str = Form(...),
    document_type: str = Form(...),
    file: UploadFile = File(...),
):
    if not consent_exists(consent_id):
        raise HTTPException(status_code=400, detail="unknown consent_id; accept the consent notice first")
    if document_type not in DOC_TYPES:
        raise HTTPException(status_code=400, detail=f"document_type must be one of {sorted(DOC_TYPES)}")
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="only PNG and JPEG files are accepted")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="file exceeds 5 MB")
    return kyc_service.check_single_document(consent_id, document_type, data)


@router.post("/verdict")
def verdict(consent_id: str = Form(...)):
    result = kyc_service.combined_verdict(consent_id)
    if result is None:
        raise HTTPException(status_code=400, detail="no documents uploaded for this consent_id")
    return result


@router.get("/specimen/{specimen_id}")
def specimen(specimen_id: str):
    result = kyc_service.get_specimen(specimen_id.upper())
    if not result:
        raise HTTPException(status_code=404, detail="unknown specimen id; use K01-K12")
    return result


@router.get("/specimen/{specimen_id}/file/{document_type}")
def specimen_file(specimen_id: str, document_type: str):
    if document_type not in DOC_TYPES:
        raise HTTPException(status_code=400, detail=f"document_type must be one of {sorted(DOC_TYPES)}")
    path = os.path.join(DATA_DIR, "kyc_documents", f"{specimen_id.upper()}_{document_type}.png")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="no such specimen document")
    # These files can be silently rewritten in place (scripts/refresh_specimen_address_proofs.py,
    # run automatically on every server boot) - a browser that cached an old response for this
    # same URL would otherwise keep "re-uploading" stale bytes to /api/kyc/upload indefinitely via
    # the demo picker's "Re-run live" button, exactly what caused a specimen to show a long-stale
    # REJECT even after the file on disk had already been refreshed.
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})
