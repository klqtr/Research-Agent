"""Keep pytest temporary artifacts inside this workspace on restricted Windows hosts."""
from pathlib import Path
import os

# Keep live model calls and email delivery disabled in tests.
# Explicit contract tests opt in with their own settings and MockTransport.
for key,value in {
    "MODEL_ENABLED":"false", "MODEL_BASE_URL":"http://127.0.0.1:11434/v1",
    "MODEL_NAME":"", "MODEL_API_KEY":"", "MODEL_PROXY_URL":"",
    "MODEL_MAX_COST_USD":"0", "MODEL_INPUT_USD_PER_MILLION":"",
    "MODEL_OUTPUT_USD_PER_MILLION":"", "MODEL_MAX_CALLS":"8",
    "MODEL_MAX_RESERVED_TOKENS":"100000", "MODEL_MAX_OUTPUT_TOKENS":"1600",
    "MAIL_ENABLED":"false", "MAIL_SMTP_PASSWORD":"",
}.items():
    os.environ["RESEARCHTRACE_"+key]=value

Path("tmp").mkdir(exist_ok=True)
