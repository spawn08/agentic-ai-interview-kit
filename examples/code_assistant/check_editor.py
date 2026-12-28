from pathlib import Path
from tempfile import TemporaryDirectory

from file_editor import EditOperation, FileEditor

with TemporaryDirectory() as folder:
    path = Path(folder) / "calc.py"
    path.write_bytes(b"value = 1 + 1\n")
    editor = FileEditor(folder)
    assert not editor.apply_edit(EditOperation("calc.py", "1", "2"))
    assert editor.apply_edit(EditOperation("calc.py", "+", "-"))
    assert not editor.create_file("calc.py", "overwrite")
    assert editor.create_file("extra.py", "pass")
    assert editor.rollback() == 2
    assert path.read_bytes() == b"value = 1 + 1\n"
    assert not (path.parent / "extra.py").exists()
print("Rollback OK")
