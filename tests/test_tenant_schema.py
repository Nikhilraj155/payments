import pytest
from pydantic import ValidationError

from app.schemas.tenant import TenantCreate


def test_tenant_slug_max_length_matches_database():
    with pytest.raises(ValidationError):
        TenantCreate(name="Test Merchant", slug="a" * 101)


def test_tenant_slug_accepts_short_kebab_case():
    tenant = TenantCreate(name="Test Merchant", slug="test-merchant")

    assert tenant.slug == "test-merchant"
