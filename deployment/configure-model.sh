#!/usr/bin/env bash
# Run interactively as root after the project owner approves the demo budget.
set -euo pipefail
umask 077

readonly config=/opt/researchtrace/shared/runtime.env
if grep -q '^RESEARCHTRACE_MODEL_API_KEY=.' "$config"; then
    printf '%s\n' 'An API key is already configured. Use the credential rotation procedure.' >&2
    exit 1
fi

IFS= read -rsp 'DeepSeek API key (hidden): ' model_key
printf '\n'
if [[ ! $model_key =~ ^[a-zA-Z0-9_-]{12,200}$ ]]; then
    printf '%s\n' 'Unexpected key format. The configuration is unchanged.' >&2
    exit 1
fi

staged=$(mktemp /opt/researchtrace/shared/runtime.XXXXXX)
trap 'rm -f -- "$staged"' EXIT
awk '!/^RESEARCHTRACE_MODEL_(API_KEY|ENABLED|MAX_CALLS|MAX_RESERVED_TOKENS|MAX_COST_USD|INPUT_USD_PER_MILLION|OUTPUT_USD_PER_MILLION)=/' "$config" > "$staged"
{
    printf 'RESEARCHTRACE_MODEL_API_KEY=%s\n' "$model_key"
    printf '%s\n' \
        'RESEARCHTRACE_MODEL_ENABLED=true' \
        'RESEARCHTRACE_MODEL_MAX_CALLS=24' \
        'RESEARCHTRACE_MODEL_MAX_RESERVED_TOKENS=600000' \
        'RESEARCHTRACE_MODEL_MAX_COST_USD=0.25' \
        'RESEARCHTRACE_MODEL_INPUT_USD_PER_MILLION=0.3' \
        'RESEARCHTRACE_MODEL_OUTPUT_USD_PER_MILLION=1.2'
} >> "$staged"
mv -T -- "$staged" "$config"
unset model_key
trap - EXIT
printf '%s\n' 'Model configuration saved with mode 0600. Recreate the app to apply it.'
