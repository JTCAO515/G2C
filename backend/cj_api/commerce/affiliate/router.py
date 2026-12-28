"""FastAPI router for L1 controlled affiliate attribution and commerce capability status."""
from dataclasses import dataclass
from datetime import datetime, timezone
import os
import secrets
from typing import Any, Callable, Mapping, Protocol

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ..orders.pii_guard import generate_safe_opaque_id
from ..registry import CommerceSwitches
from .links import UnsafeDestinationError, build_affiliate_link


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class AffiliateClickRecord:
    click_id: str
    sub_id: str
    partner_id: str
    product_type: str
    destination_url_hash: str
    affiliate_active: bool
    created_at: datetime


class ClickRecorder(Protocol):
    def record(self, click: AffiliateClickRecord) -> None: ...


class InMemoryClickRecorder:
    def __init__(self) -> None:
        self.clicks: list[AffiliateClickRecord] = []

    def record(self, click: AffiliateClickRecord) -> None:
        self.clicks.append(click)


class PostgresClickRecorder:
    """Inserts anonymous L1 click attribution rows into public.cj_commerce_affiliate_clicks."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def record(self, click: AffiliateClickRecord) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                'INSERT INTO public.cj_commerce_affiliate_clicks ('
                'click_id, sub_id, partner_id, product_type, destination_url_hash, affiliate_active, created_at'
                ') VALUES (%s, %s, %s, %s, %s, %s, %s)',
                (
                    click.click_id,
                    click.sub_id,
                    click.partner_id,
                    click.product_type,
                    click.destination_url_hash,
                    click.affiliate_active,
                    click.created_at,
                ),
            )


class AffiliateLinkRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')

    partner_id: str = Field(min_length=1, max_length=64)
    product_type: str = Field(min_length=1, max_length=64)
    destination_url: str | None = Field(default=None, max_length=1024)
    venue_id: str | None = Field(default=None, max_length=128)
    venue_name: str | None = Field(default=None, max_length=256)
    session_seed: str | None = Field(default=None, max_length=256)


def register_commerce_affiliate_routes(
    app: FastAPI,
    *,
    click_recorder: ClickRecorder | None = None,
    env_provider: Callable[[], Mapping[str, str]] | None = None,
) -> None:
    """Mount read-only capability summary and L1 affiliate link attribution endpoints.

    Never leaks raw affiliate IDs, secrets, or session_seed in responses or click records.
    """
    read_env = (lambda: os.environ) if env_provider is None else env_provider

    @app.get('/v1/commerce/capabilities')
    def commerce_capabilities() -> dict[str, object]:
        switches = CommerceSwitches.from_env(read_env())
        return switches.public_summary()

    @app.post('/v1/commerce/affiliate/link')
    def create_affiliate_link(body: AffiliateLinkRequest) -> dict[str, object]:
        env = read_env()
        switches = CommerceSwitches.from_env(env)
        try:
            result = build_affiliate_link(
                partner_id=body.partner_id,
                product_type=body.product_type,
                destination_url=body.destination_url,
                venue_id=body.venue_id,
                venue_name=body.venue_name,
                session_seed=body.session_seed,
                env=env,
                switches=switches,
            )
        except (ValueError, UnsafeDestinationError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        click = AffiliateClickRecord(
            click_id=generate_safe_opaque_id('ac', 16),
            sub_id=result.sub_id,
            partner_id=result.partner_id,
            product_type=result.product_type,
            destination_url_hash=result.destination_url_hash,
            affiliate_active=result.affiliate_active,
            created_at=_utc_now(),
        )
        if click_recorder is not None:
            click_recorder.record(click)

        return {
            'click_id': click.click_id,
            'partner_id': result.partner_id,
            'product_type': result.product_type,
            'url': result.url,
            'sub_id': result.sub_id,
            'destination_url_hash': result.destination_url_hash,
            'affiliate_active': result.affiliate_active,
            'official_only': result.official_only,
            'disclosure': result.disclosure,
            'official_guidance_en': result.official_guidance_en,
            'official_guidance_zh': result.official_guidance_zh,
        }
