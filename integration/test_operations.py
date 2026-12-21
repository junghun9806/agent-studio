"""Exercise per-user helpers using only test homes, mock processes and fake CLIs."""
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import studio
from backend.runtime import Runtime, write
from backend.service import Service

ROOT = Path(__file__).resolve().parents[1]


class Operations(unittest.TestCase):
    def test_service_url_is_private_and_not_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {"STUDIO_SERVICE":"1", "RUNTIME_DIRECTORY":tmp, "STUDIO_OPENCLAW_ENABLED":"1"}
            out = StringIO()
            old = os.umask(0o077)
            self.addCleanup(os.umask, old)
            with patch.dict(os.environ, env), patch.object(sys,"argv",["studio","serve","--db",str(home/"db")]), \
                    patch("studio.ThreadingHTTPServer") as server, redirect_stdout(out):
                server.return_value.__enter__.return_value.server_port = 8765
                studio.main()
            target = home / "access-url"
            self.assertEqual(target.stat().st_mode & 0o777, 0o600)
            self.assertIn("#access=",target.read_text())
            self.assertNotIn("#access=",out.getvalue())
            self.assertNotIn(target.read_text().split("=")[-1].strip(), out.getvalue())

    def test_update_rejects_bad_release_and_can_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            launcher = home / ".local/bin/openclaw"
            base = home / ".local/share/openclaw-cli"
            launcher.parent.mkdir(parents=True)
            base.mkdir(parents=True)
            initial = b'#!/bin/sh\n# Agent Studio managed OpenClaw launcher\necho \'{"valid":true}\'\n'
            launcher.write_bytes(initial)
            launcher.chmod(0o700)
            npm = home / "npm"
            npm.write_text("""#!/bin/sh
set -eu
mkdir -p "$3/node_modules/.bin"
cat >"$3/node_modules/.bin/openclaw" <<'END'
#!/bin/sh
case "$1" in
    --version) echo 'OpenClaw 2026.12.15' ;;
    config) echo "{\\"valid\\":${IS_VALID}}" ;;
esac
END
chmod +x "$3/node_modules/.bin/openclaw"
""")
            npm.chmod(0o700)
            db = home / "data/studio.sqlite3"
            Service(db)
            rt = Runtime(db)
            write(rt.active, {"generation":"test"})
            rt.folder().mkdir()
            write(rt.folder()/"openclaw.json",{})
            def run(*args, valid="true"):
                # Override only the checkout root in this test. Never touch the user's real DB.
                code = ("import runpy, pathlib; d=runpy.run_path('scripts/update-openclaw.py'); "
                        "d['main'].__globals__['ROOT']=pathlib.Path.home(); d['main']()")
                return subprocess.run([sys.executable,"-B","-c",code,*args], cwd=ROOT, capture_output=True,
                    env=dict(os.environ, HOME=tmp, PATH=tmp+":"+os.environ["PATH"], IS_VALID=valid),timeout=10)
            self.assertNotEqual(run("--version","2026.12.15",valid="false").returncode,0)
            self.assertEqual(launcher.read_bytes(), initial)
            result = run("--version","2026.12.15")
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertNotEqual(launcher.read_bytes(), initial)
            result = run("--rollback")
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(launcher.read_bytes(),initial)
