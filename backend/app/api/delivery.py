from fastapi import APIRouter, Depends, HTTPException
from pymongo.errors import PyMongoError

from app.core.database import Database
from app.core.security import verify_integration_secret
from app.models.delivery import DeliveryCallback, DeliveryClaim, DeliveryResult
from app.services.delivery import DeliveryConflict, DeliveryNotFound, claim_delivery, confirm_delivery

router = APIRouter(
    prefix="/internal/notifications", tags=["Integración"], dependencies=[Depends(verify_integration_secret)],
)


@router.post("/{notification_id}/delivery/claim")
async def start_delivery(notification_id: str, payload: DeliveryClaim, database: Database) -> dict[str, bool]:
    try:
        return {"claimed": await claim_delivery(database, notification_id, payload)}
    except DeliveryNotFound:
        raise HTTPException(status_code=404, detail="Entrega no encontrada.") from None
    except PyMongoError:
        raise HTTPException(status_code=503, detail="No se pudo reservar la entrega.") from None


@router.patch("/{notification_id}/delivery")
async def delivery_callback(notification_id: str, payload: DeliveryCallback, database: Database) -> DeliveryResult:
    try:
        return await confirm_delivery(database, notification_id, payload)
    except DeliveryNotFound:
        raise HTTPException(status_code=404, detail="Entrega no encontrada.") from None
    except DeliveryConflict:
        raise HTTPException(status_code=409, detail="La entrega no admite esa confirmación.") from None
    except PyMongoError:
        raise HTTPException(status_code=503, detail="No se pudo confirmar la entrega.") from None
