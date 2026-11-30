from app.core.config import settings, validate_runtime_settings


def test_production_accepts_no_auth_settings(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "internal_api_token", "internal-token")
    monkeypatch.setattr(settings, "frontend_url", "https://nazar.example.com")

    validate_runtime_settings()
