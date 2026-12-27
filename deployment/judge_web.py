"""Adjust the image's static UI for routes reserved to the operator."""

from pathlib import Path


def replace_once(path: Path, original: str, replacement: str) -> None:
    contents = path.read_text(encoding="utf-8")
    if contents.count(original) != 1:
        raise ValueError(f"Review the judge UI change in {path}: {original}")
    path.write_text(contents.replace(original, replacement), encoding="utf-8")


web = Path("src/web")
replace_once(web / "index.html", '<button id="model-health">', '<button id="model-health" hidden>')
replace_once(
    web / "index.html",
    '<label class="check"><input type="checkbox" id="allow-capability-probe">',
    '<label class="check hidden"><input type="checkbox" id="allow-capability-probe">',
)
replace_once(web / "index.html", '<button id="model-capabilities">', '<button id="model-capabilities" hidden>')
# The operator uses the same assets and model restrictions, with watch controls.
(web / "owner.html").write_bytes((web / "index.html").read_bytes())
replace_once(web / "index.html", 'class="watch-config"', 'class="watch-config hidden"')
replace_once(web / "app.js", "async function loadWatches(){", "async function loadWatches(){\n if (document.querySelector('.watch-config').classList.contains('hidden')) return;")
