"""Creative Intelligence: secure media upload, Pillow pixel/tone inspection, and media gallery."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import FileResponse
from PIL import Image
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.permissions import AuthContext, require_permission
from ..db.session import get_db
from ..models.entities import AdVariant, Campaign, CreativeAsset
from ..services.audit_service import record_audit_log


router = APIRouter(prefix="/creatives", tags=["Creative Intelligence"])

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm", ".csv", ".xlsx"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm"}


def _inspect_image(path: Path) -> tuple[int, int, str, dict[str, Any]]:
    """Run real Pillow inspection for dimensions, aspect ratio, and dominant foreground tone."""
    with Image.open(path) as img:
        width, height = img.size
        rgb = img.convert("RGB").resize((96, 96))
        fg_lum: list[int] = []
        for y in range(rgb.height):
            for x in range(rgb.width):
                r, g, b = rgb.getpixel((x, y))
                if min(r, g, b) < 245:
                    fg_lum.append((299 * r + 587 * g + 114 * b) // 1000)

        if not fg_lum:
            tone = "uncertain"
            dark_frac = 0.0
            light_frac = 0.0
        else:
            dark_frac = sum(v < 100 for v in fg_lum) / len(fg_lum)
            light_frac = sum(v >= 200 for v in fg_lum) / len(fg_lum)
            if dark_frac >= 0.65:
                tone = "dark"
            elif dark_frac < 0.30 and light_frac >= 0.45:
                tone = "light"
            else:
                tone = "balanced"

    return width, height, tone, {
        "inspection_method": "Pillow pixel & dimension analysis",
        "dimensions": f"{width}x{height}",
        "aspect_ratio": round(width / height, 2) if height else None,
        "dominant_foreground_tone": tone,
        "dark_pixel_fraction": round(dark_frac, 3),
        "light_pixel_fraction": round(light_frac, 3),
        "semantic_cv_performed": False,
        "note": "Pixel tone and resolution were directly measured. Semantic object/text OCR requires an external vision model (not enabled).",
    }


@router.get("")
def list_creatives(
    campaign_id: str | None = Query(default=None),
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    q = db.query(CreativeAsset).filter(CreativeAsset.organization_id == ctx.organization.id)
    if campaign_id:
        q = q.filter(CreativeAsset.campaign_id == campaign_id)
    items = q.order_by(CreativeAsset.created_at.desc()).all()
    return {
        "creatives": [
            {
                "id": item.id,
                "campaign_id": item.campaign_id,
                "ad_id": item.ad_id,
                "filename": item.filename,
                "mime_type": item.mime_type,
                "asset_type": item.asset_type,
                "file_size_bytes": item.file_size_bytes,
                "width": item.width,
                "height": item.height,
                "dominant_tone": item.dominant_tone,
                "analysis": item.analysis_json,
                "preview_url": f"{settings.API_PREFIX}/creatives/{item.id}/file",
                "created_at": item.created_at.isoformat(),
            }
            for item in items
        ]
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_creative(
    file: UploadFile = File(...),
    campaign_id: str | None = Form(default=None),
    ad_id: str | None = Form(default=None),
    ctx: AuthContext = Depends(require_permission("creative:upload")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if campaign_id:
        camp = (
            db.query(Campaign)
            .filter(Campaign.id == campaign_id, Campaign.organization_id == ctx.organization.id)
            .first()
        )
        if not camp:
            raise HTTPException(status_code=404, detail="Campaign not found in your organization.")

    orig_name = Path(file.filename or "upload.bin").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    content = await file.read()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File exceeds {settings.MAX_UPLOAD_MB} MB upload limit.")

    org_dir = settings.UPLOAD_DIR / ctx.organization.id
    org_dir.mkdir(parents=True, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest = org_dir / stored_name
    dest.write_bytes(content)

    asset_type = "image" if ext in IMAGE_EXTS else ("video" if ext in VIDEO_EXTS else "document")
    width = height = None
    tone = None
    analysis: dict[str, Any] = {
        "inspection_method": "file_metadata_only",
        "file_size_bytes": len(content),
        "semantic_cv_performed": False,
        "note": (
            "Video/document metadata recorded. Frame-level video computer vision is not enabled in local zero-cost mode."
        ),
    }

    if asset_type == "image":
        try:
            width, height, tone, analysis = _inspect_image(dest)
        except Exception as exc:
            analysis = {
                "inspection_method": "metadata_fallback",
                "error": f"Image decoding failed: {exc}",
                "semantic_cv_performed": False,
            }

    record = CreativeAsset(
        organization_id=ctx.organization.id,
        campaign_id=campaign_id or None,
        ad_id=ad_id or None,
        filename=orig_name,
        file_path=str(dest),
        mime_type=file.content_type or "application/octet-stream",
        asset_type=asset_type,
        file_size_bytes=len(content),
        width=width,
        height=height,
        dominant_tone=tone,
        analysis_json=analysis,
        uploaded_by=ctx.user.id,
    )
    db.add(record)
    db.flush()
    record_audit_log(
        db,
        organization_id=ctx.organization.id,
        user_id=ctx.user.id,
        action="creative.uploaded",
        resource_type="creative_asset",
        resource_id=record.id,
        details={"filename": orig_name, "asset_type": asset_type},
    )
    db.commit()

    return {
        "id": record.id,
        "filename": record.filename,
        "asset_type": record.asset_type,
        "width": record.width,
        "height": record.height,
        "dominant_tone": record.dominant_tone,
        "analysis": record.analysis_json,
        "preview_url": f"{settings.API_PREFIX}/creatives/{record.id}/file",
    }


@router.get("/{creative_id}/file")
def get_creative_file(
    creative_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> FileResponse:
    asset = (
        db.query(CreativeAsset)
        .filter(CreativeAsset.id == creative_id, CreativeAsset.organization_id == ctx.organization.id)
        .first()
    )
    if not asset:
        raise HTTPException(status_code=404, detail="Creative asset not found.")
    path = Path(asset.file_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Stored asset file is missing on disk.")
    return FileResponse(path, media_type=asset.mime_type, filename=asset.filename)


@router.post("/{creative_id}/analyze")
def analyze_creative_brand_fit(
    creative_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:read")),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    asset = (
        db.query(CreativeAsset)
        .filter(CreativeAsset.id == creative_id, CreativeAsset.organization_id == ctx.organization.id)
        .first()
    )
    if not asset:
        raise HTTPException(status_code=404, detail="Creative asset not found.")

    analysis = dict(asset.analysis_json or {})
    brand_guidelines = (ctx.organization.brand_guidelines or "").strip()
    ad = (
        db.query(AdVariant)
        .filter(AdVariant.id == asset.ad_id, AdVariant.organization_id == ctx.organization.id)
        .first()
        if asset.ad_id
        else None
    )

    checks = {
        "has_brand_guidelines": bool(brand_guidelines),
        "brand_guidelines_excerpt": brand_guidelines[:200] if brand_guidelines else None,
        "cta_present": bool(ad and ad.cta),
        "cta_text": ad.cta if ad else None,
        "copy_present": bool(ad and ad.ad_copy),
        "visual_tone": asset.dominant_tone,
        "resolution": f"{asset.width}x{asset.height}" if asset.width and asset.height else None,
        "recommendation": (
            f"Asset tone is '{asset.dominant_tone}' at {asset.width}x{asset.height}."
            if asset.width
            else "Metadata verified; attach ad copy & CTA to evaluate full message alignment."
        ),
    }
    analysis["brand_and_cta_check"] = checks
    asset.analysis_json = analysis
    db.commit()
    return {"id": asset.id, "analysis": asset.analysis_json}


@router.delete("/{creative_id}")
def delete_creative(
    creative_id: str,
    ctx: AuthContext = Depends(require_permission("campaign:write")),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    asset = (
        db.query(CreativeAsset)
        .filter(CreativeAsset.id == creative_id, CreativeAsset.organization_id == ctx.organization.id)
        .first()
    )
    if not asset:
        raise HTTPException(status_code=404, detail="Creative asset not found.")
    path = Path(asset.file_path)
    if path.exists():
        path.unlink(missing_ok=True)
    db.delete(asset)
    db.commit()
    return {"status": "deleted"}

