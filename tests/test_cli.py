"""Smoke tests for the command-line interface."""

from app.cli import main


def test_cli_runs_mock_search(capsys):
    code = main(
        [
            "--origin", "Porto",
            "--from", "2026-08-01",
            "--to", "2026-08-15",
            "--min-days", "7",
            "--destinations", "3",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    assert "Melhor rota" in out
    assert "Total: €" in out


def test_cli_rejects_bad_window(capsys):
    code = main(
        [
            "--origin", "Porto",
            "--from", "2026-08-15",
            "--to", "2026-08-01",  # inverted
            "--min-days", "7",
            "--destinations", "3",
        ]
    )
    assert code == 2
    err = capsys.readouterr().err
    assert "inválida" in err.lower() or "invalid" in err.lower()
