from pathlib import Path
import tomllib


ROOT = Path(__file__).parent.parent


def test_browser_and_worker_use_the_same_google_client() -> None:
    config = tomllib.loads((ROOT / "wrangler.toml").read_text(encoding="utf-8"))
    sign_in = (ROOT / "frontend/src/GoogleSignIn.tsx").read_text(encoding="utf-8")

    assert f'CLIENT_ID = "{config["vars"]["GOOGLE_CLIENT_ID"]}"' in sign_in
