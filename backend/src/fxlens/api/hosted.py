"""The API as it runs online (docs/hosting.md, spec section 27).

Same app as `fxlens serve`, but every request must carry the shared key that the Cloudflare
Worker adds, because the host's own address is public. Without FXLENS_API_KEY it refuses to
start, so a missing setting cannot leave the data open.
"""

from fxlens.api.app import create_app
from fxlens.config import load_api_key

app = create_app(api_key=load_api_key())
