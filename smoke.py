"""Prüft die ausgelieferte App mit Musterakte und temporärem PDF-Export."""
from pathlib import Path
from tempfile import TemporaryDirectory

from ausgabe import preview_steps, save_preview_steps


def check(window):
    import bildtext
    from schwarz_ui.view import BASE

    assert bildtext.OcrEngine
    view = window.view
    assert view.load_path(BASE / "Musterakte.pdf")
    view.names.setPlainText("Alpha Testfall\nBeta Muster\nGamma Beispiel")
    view.pending_config = view.current_inputs()
    list(view.analyse_steps())
    assert len(view.items) == 4 and view.conflicts
    for (p, i), conflict in view.conflicts.items():
        view.items[p][0][i] = conflict.resolve("full")
    args = view.doc, view.items, set(range(4))
    steps = preview_steps(*args)
    try:
        while True:
            next(steps)
    except StopIteration as result:
        proof = result.value
    with TemporaryDirectory() as folder:
        path = Path(folder) / "Musterakte_geschwärzt.pdf"
        list(save_preview_steps(proof, *args, path))
        assert list(path.parent.iterdir()) == [path]
        assert path.read_bytes() == proof.pdf_bytes
