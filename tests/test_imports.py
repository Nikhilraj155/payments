def test_app_imports():
    from app.main import app
    from app.models import Base, Payment, Tenant

    assert app.title == "Payment Service API"
    assert Base.metadata.tables
    assert Tenant.__tablename__ == "tenants"
    assert Payment.__tablename__ == "payments"
