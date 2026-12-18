"""Tests for the code-scanning (CodeQL) fixes.

Covers: error messages that no longer echo exception text, the login
``next`` open-redirect gap, preview task ids used in file paths, the SFTP/SCP
host-key check and ``manage_users.py secret`` output.
"""

from __future__ import annotations

import json
import os
import smtplib
import socket
import subprocess
import sys
import time
import uuid
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock, patch

import paramiko
import pytest

from app import errors

_REPO = Path(__file__).resolve().parent.parent
_TEST_USERS = {"admin": {"password_hash": "$2b$12$placeholder", "role": "admin"}}


@pytest.fixture
def app():
    os.environ.setdefault("SECRET_KEY", "test-secret-key-for-ci")
    os.environ.setdefault("FMG_PRIMARY_HOST", "127.0.0.1")
    from app import create_app

    return create_app()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def admin_session(client):
    with client.session_transaction() as sess:
        sess["user"] = "admin"
        sess["role"] = "admin"
        sess["_csrf_token"] = "test-csrf"
        sess["login_at"] = int(time.time())
    with mock.patch("app.auth._load_users", return_value=_TEST_USERS):
        yield


def _post(client, url, payload=None):
    kwargs = {"headers": {"X-CSRF-Token": "test-csrf"}}
    if payload is not None:
        kwargs["data"] = json.dumps(payload)
        kwargs["content_type"] = "application/json"
    return client.post(url, **kwargs)


# ── app/errors.py ─────────────────────────────────────────────────────────────


def test_public_message_uses_first_arg_text():
    assert errors.public_message(ValueError("port must be 1-65535")) == (
        "port must be 1-65535"
    )


def test_public_message_drops_keyerror_quotes():
    # str(KeyError("Job x not found")) is "'Job x not found'"
    assert errors.public_message(KeyError("Job x not found")) == "Job x not found"


def test_public_message_falls_back_when_empty():
    assert errors.public_message(ValueError()) == errors.DEFAULT_PUBLIC
    assert errors.public_message(KeyError(42), "nope") == "nope"


def test_internal_error_logs_detail_and_hides_it():
    with patch("app.errors.app_log") as log:
        msg = errors.internal_error("unit", "Backup failed", OSError("/secret/path"))
    assert msg == "Backup failed. Details are in the server log."
    assert "/secret/path" not in msg
    logged = log.call_args.args[2]
    assert "OSError" in logged and "/secret/path" in logged


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (socket.gaierror("detail-xyz"), "Host name could not be resolved"),
        (ConnectionRefusedError(111, "detail-xyz"), "Connection refused"),
        (TimeoutError("detail-xyz"), "Connection timed out"),
        (smtplib.SMTPAuthenticationError(535, b"detail-xyz"), "Sign-in failed"),
        (paramiko.AuthenticationException("detail-xyz"), "Sign-in failed"),
        (RuntimeError("detail-xyz"), "Connection failed"),
    ],
)
def test_connection_error_maps_type_to_fixed_message(exc, expected):
    with patch("app.errors.app_log"):
        msg = errors.connection_error("unit", exc)
    assert msg.startswith(expected)
    assert "detail-xyz" not in msg


def test_device_error_shows_fmg_error_text_only():
    from app.fmg_client import FMGError

    assert errors.device_error("unit", "Check failed", FMGError("FW1: HTTP 500")) == (
        "FW1: HTTP 500"
    )
    with patch("app.errors.app_log"):
        msg = errors.device_error("unit", "Check failed", KeyError("vdom"))
    assert msg == "Check failed. Details are in the server log."


# ── Routes no longer echo exception text ──────────────────────────────────────


def test_backup_run_now_hides_unexpected_error_text(
    client, admin_session, monkeypatch
):
    monkeypatch.setenv("BACKUP_ZIP_PASSWORD", "zip-secret")
    with (
        patch(
            "app.routes.backup_routes.backup_engine.create_backup",
            side_effect=PermissionError("/var/backups/secret-dir: denied"),
        ),
        patch("app.errors.app_log"),
    ):
        resp = _post(client, "/admin/api/backup/run-now")
    assert resp.status_code == 500
    body = resp.get_data(as_text=True)
    assert "secret-dir" not in body
    assert "Backup failed. Details are in the server log." in body


def test_backup_job_not_found_message_is_clean(client, admin_session):
    with patch(
        "app.routes.backup_routes.backup_scheduler.get_job_status",
        side_effect=KeyError("Job abc not found"),
    ):
        resp = client.get("/admin/api/backup/jobs/abc/status")
    assert resp.status_code == 404
    assert resp.get_json() == {"error": "Job abc not found"}


def test_validation_message_still_shown(client, admin_session):
    with patch(
        "app.routes.admin_routes._sched.create_job",
        side_effect=ValueError("time must be HH:MM format"),
    ):
        resp = _post(client, "/admin/api/config-diff/jobs", {"time": "x"})
    assert resp.status_code == 400
    assert resp.get_json() == {"error": "time must be HH:MM format"}


def test_unhandled_api_error_has_no_detail(app):
    @app.route("/api/_boom_for_test")
    def _boom():
        raise RuntimeError("/etc/secret-path leaked")

    with app.test_client() as c:
        with c.session_transaction() as sess:
            sess["user"] = "admin"
            sess["role"] = "admin"
            sess["login_at"] = int(time.time())
        with patch("app.app_logger.app_log"):
            resp = c.get("/api/_boom_for_test")
    assert resp.status_code == 500
    body = resp.get_data(as_text=True)
    assert "secret-path" not in body
    assert resp.get_json() == {"error": "Internal server error"}


def test_smtp_test_connection_hides_library_text():
    from app import smtp_client

    with (
        patch.object(
            smtp_client, "send_email", side_effect=OSError("mail.internal:25 detail")
        ),
        patch("app.errors.app_log"),
    ):
        res = smtp_client.test_connection("ops@example.com")
    assert res["ok"] is False
    assert "mail.internal" not in res["error"]


def test_smtp_test_connection_shows_setup_message():
    from app import smtp_client

    with patch.object(
        smtp_client, "send_email", side_effect=RuntimeError("SMTP host not configured")
    ):
        res = smtp_client.test_connection("ops@example.com")
    assert res == {"ok": False, "error": "SMTP host not configured"}


# ── Login "next" redirect ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "/\\evil.example",
        "/\\\\evil.example",
        "\\\\evil.example",
        "//evil.example",
        "https://evil.example",
        "/\\/evil.example",
    ],
)
def test_login_next_never_leaves_the_site(url):
    """The value the login view redirects to is the cleaned one; it must not
    have a host or scheme, and must not start with // (protocol-relative)."""
    from urllib.parse import urlparse

    from app.routes.auth_routes import _clean_next, _safe_redirect

    target = _clean_next(url)
    if _safe_redirect(target):
        parsed = urlparse(target)
        assert not parsed.netloc and not parsed.scheme
        assert not target.startswith("//") and "\\" not in target


def test_safe_redirect_allows_local_paths():
    from app.routes.auth_routes import _safe_redirect

    assert _safe_redirect("/firewalls?adom=root") is True
    assert _safe_redirect("/login") is False


@pytest.mark.parametrize(
    ("nxt", "local"),
    [("/\\evil.example", False), ("/firewalls?adom=root", True)],
)
def test_login_view_redirect_target(client, nxt, local):
    with client.session_transaction() as sess:
        sess["_csrf_token"] = "test-csrf"
    with patch(
        "app.routes.auth_routes.authenticate", return_value=("admin", [])
    ), patch("app.routes.auth_routes._is_rate_limited", return_value=False):
        resp = client.post(
            "/login",
            query_string={"next": nxt},
            data={"username": "admin", "password": "pw", "csrf_token": "test-csrf"},
            headers={"X-CSRF-Token": "test-csrf"},
        )
    assert resp.status_code in (302, 303)
    from urllib.parse import urlparse

    location = resp.headers["Location"]
    parsed = urlparse(location)
    # Either relative, or an absolute URL back to this test server.
    assert parsed.netloc in ("", "localhost")
    assert not parsed.path.startswith("//")
    assert "\\" not in location
    if local:
        assert location.endswith("/firewalls?adom=root")


# ── Preview task ids ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("bad", ["../../etc/passwd", "..", "abc", "", "a/b"])
def test_task_path_refuses_non_uuid_ids(bad):
    from app.routes import pending_changes_routes as pc

    assert pc._task_path(bad) is None
    assert pc._read_task(bad) is None


def test_task_path_accepts_uuid_inside_task_dir():
    from app.routes import pending_changes_routes as pc

    tid = str(uuid.uuid4())
    path = pc._task_path(tid)
    assert path is not None and path.name == f"{tid}.json"
    assert str(path).startswith(os.path.realpath(pc._TASK_DIR))


def test_write_task_refuses_bad_id():
    from app.routes import pending_changes_routes as pc

    with pytest.raises(ValueError):
        pc._write_task("../x", {})


def test_task_status_route_404_for_crafted_id(client, admin_session):
    resp = client.get("/api/pending-changes/task/..%2F..%2Fetc%2Fpasswd")
    assert resp.status_code == 404


# ── SFTP/SCP host keys ────────────────────────────────────────────────────────


def test_ssh_client_rejects_unknown_hosts(tmp_path, monkeypatch):
    from app import backup_scheduler as bs

    monkeypatch.setenv("BACKUP_SSH_KNOWN_HOSTS", str(tmp_path / "none"))
    client = bs._ssh_client()
    assert isinstance(client._policy, paramiko.RejectPolicy)


def test_ssh_client_loads_app_known_hosts(tmp_path, monkeypatch):
    from app import backup_scheduler as bs

    key = paramiko.RSAKey.generate(1024)
    kh = tmp_path / "known_hosts"
    kh.write_text(f"backup.example {key.get_name()} {key.get_base64()}\n")
    monkeypatch.setenv("BACKUP_SSH_KNOWN_HOSTS", str(kh))
    client = bs._ssh_client()
    assert "backup.example" in client.get_host_keys()


@pytest.mark.parametrize("protocol", ["sftp", "scp"])
def test_test_connection_explains_untrusted_host(monkeypatch, tmp_path, protocol):
    from app import backup_scheduler as bs

    monkeypatch.setenv("BACKUP_SSH_KNOWN_HOSTS", str(tmp_path / "kh"))
    fake = MagicMock()
    fake.connect.side_effect = paramiko.SSHException(
        "Server 'backup.example' not found in known_hosts"
    )
    with patch.object(bs, "_ssh_client", return_value=fake):
        res = bs.test_connection(
            {"protocol": protocol, "host": "backup.example", "port": 22}
        )
    assert res["success"] is False
    assert "not trusted" in res["message"] and "ssh-keyscan" in res["message"]
    fake.close.assert_called_once()


def test_test_connection_hides_library_text(monkeypatch):
    from app import backup_scheduler as bs

    fake = MagicMock()
    fake.connect.side_effect = paramiko.AuthenticationException("detail-xyz")
    with (
        patch.object(bs, "_ssh_client", return_value=fake),
        patch("app.errors.app_log"),
    ):
        res = bs.test_connection(
            {"protocol": "sftp", "host": "backup.example", "port": 22}
        )
    assert res["success"] is False
    assert res["message"].startswith("Sign-in failed")
    assert "detail-xyz" not in res["message"]


@pytest.mark.parametrize("protocol", ["sftp", "scp"])
def test_transfer_file_refuses_untrusted_host(monkeypatch, tmp_path, protocol):
    from app import backup_scheduler as bs

    fake = MagicMock()
    fake.connect.side_effect = paramiko.SSHException(
        "Server 'backup.example' not found in known_hosts"
    )
    src = tmp_path / "b.zip"
    src.write_bytes(b"x")
    with (
        patch.object(bs, "_ssh_client", return_value=fake),
        pytest.raises(Exception) as info,
    ):
        bs.transfer_file(
            {"protocol": protocol, "host": "backup.example", "port": 22}, src, "b.zip"
        )
    assert "not trusted" in str(info.value)
    fake.open_sftp.assert_not_called()
    fake.get_transport.assert_not_called()


def test_no_auto_add_policy_left():
    src = (_REPO / "app" / "backup_scheduler.py").read_text()
    assert "AutoAddPolicy" not in src
    assert "WarningPolicy" not in src


# ── manage_users.py secret ────────────────────────────────────────────────────


def test_manage_users_secret_refuses_when_not_a_terminal():
    """Piped or redirected output never receives a SECRET_KEY."""
    proc = subprocess.run(
        [sys.executable, str(_REPO / "manage_users.py"), "secret"],
        cwd=_REPO,
        capture_output=True,
        text=True,
        env={**os.environ, "SECRET_KEY": "test-secret-key-for-ci"},
        timeout=60,
    )
    assert proc.returncode == 1
    assert proc.stdout == ""
    assert "SECRET_KEY=" not in proc.stderr
    assert "not a terminal" in proc.stderr


def test_manage_users_secret_prints_once_on_a_terminal(monkeypatch, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "manage_users_under_test", _REPO / "manage_users.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True, raising=False)
    with patch("app.auth.generate_secret_key", return_value="k" * 64):
        mod.cmd_secret(None)
    out = capsys.readouterr().out
    assert out.count("k" * 64) == 1
    assert "SECRET_KEY=" + "k" * 64 in out
